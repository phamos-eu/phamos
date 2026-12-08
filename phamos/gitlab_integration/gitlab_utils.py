from frappe.auth import get_decrypted_password
import requests
import frappe
from frappe.utils import now_datetime
import json
import hashlib
import hmac
import time
from datetime import datetime, timedelta


def _set_gitlab_issue_value_with_retry(name, data, max_retries=3):
    """frappe.db.set_value with retry-on-lock-timeout.

    Concurrent GitLab webhooks landing for the same issue can hit MySQL's
    lock wait timeout (1205) while another request holds the row lock.
    Retrying the same write after a short backoff resolves the transient
    contention without changing what gets written or when.

    No rollback before the retry: a lock wait timeout only undoes the failed
    statement (a deadlock is already rolled back by the server), while a
    rollback here would also drop the caller's earlier writes — on a Timesheet
    Record submit, the submit itself (phamos/phamos#1636).
    """
    for attempt in range(max_retries + 1):
        try:
            frappe.db.set_value("GitLab Issue", name, data, update_modified=True)
            return
        except (frappe.QueryTimeoutError, frappe.QueryDeadlockError):
            if attempt < max_retries:
                time.sleep(1 + attempt)
                continue
            raise


def sync_touch_time_on_timesheet_change(doc, method=None):
    """Recompute the linked GitLab Issue's Total Touch Time whenever a Timesheet
    Record referencing it is submitted or cancelled, so the field on the issue
    always matches the SUM(actual_time) the dashboard's Touch Time KPI is built
    from (see _build_touch_time_kpis in gitlab_issue_dashboard.py). A Timesheet
    Record counts as long as its parent Timesheet is Draft or Submitted (not
    Cancelled).

    Runs as a job after the submit or cancel is committed (phamos/phamos#1636):
    written in the request, a webhook holding the issue row froze the user's
    submit, and a lock timeout could roll the submit back."""
    if not doc.gitlab_issue:
        return
    frappe.enqueue(
        "phamos.gitlab_integration.gitlab_utils.sync_touch_time",
        issue_name=doc.gitlab_issue,
        enqueue_after_commit=True,
    )


def sync_touch_time(issue_name):
    """Set the GitLab Issue's Total Touch Time to the SUM(actual_time) of its
    counted Timesheet Records — see sync_touch_time_on_timesheet_change."""
    total = frappe.db.sql(
        """
        SELECT SUM(tr.actual_time)
        FROM `tabTimesheet Record` tr
        JOIN `tabTimesheet` t ON t.name = tr.timesheet
        WHERE t.docstatus IN (0, 1) AND tr.gitlab_issue = %s
        """,
        issue_name,
    )[0][0] or 0

    _set_gitlab_issue_value_with_retry(issue_name, {"total_touch_time": total})


def sync_cycle_time_start(issue_name):
    """Resolve Cycle Time Started At: the earliest Timesheet Record on this issue
    logged on/after Cycle Start Label Set At and, once the issue is closed,
    on/before closed_at (parent Timesheet Draft or Submitted, not Cancelled —
    same rule as Touch Time). A Timesheet Record logged after closed_at (e.g.
    bad/retroactive data) is excluded from consideration entirely, so it can
    never resolve a cycle_time_started_at later than the issue's own Cycle
    Time end point. Left blank if the trigger label hasn't been set yet, or no
    qualifying Timesheet Record exists yet."""
    issue = frappe.db.get_value(
        "GitLab Issue", issue_name, ["cycle_start_label_set_at", "closed_at"], as_dict=True
    )
    if not issue or not issue.cycle_start_label_set_at:
        return

    conditions = ["t.docstatus IN (0, 1)", "tr.gitlab_issue = %(issue)s", "tr.from_time >= %(label_set_at)s"]
    params = {"issue": issue_name, "label_set_at": issue.cycle_start_label_set_at}
    if issue.closed_at:
        conditions.append("tr.to_time <= %(closed_at)s")
        params["closed_at"] = issue.closed_at

    started_at = frappe.db.sql(
        f"""
        SELECT MIN(tr.from_time)
        FROM `tabTimesheet Record` tr
        JOIN `tabTimesheet` t ON t.name = tr.timesheet
        WHERE {" AND ".join(conditions)}
        """,
        params,
    )[0][0]

    _set_gitlab_issue_value_with_retry(issue_name, {"cycle_time_started_at": started_at})


def sync_cycle_time_start_on_timesheet_change(doc, method=None):
    """Re-resolve Cycle Time Started At whenever a Timesheet Record on this issue
    is submitted or cancelled — see sync_cycle_time_start. Queued after commit
    like sync_touch_time_on_timesheet_change."""
    if not doc.gitlab_issue:
        return
    frappe.enqueue(
        "phamos.gitlab_integration.gitlab_utils.sync_cycle_time_start",
        issue_name=doc.gitlab_issue,
        enqueue_after_commit=True,
    )


def get_gitlab_headers():
    settings = frappe.get_single("GitLab Settings")
    return {
        "PRIVATE-TOKEN": get_decrypted_password("GitLab Settings", "GitLab Settings", "access_token")
    }


# Cache so we don't call /api/v4/users/{id} more than once per user per sync run
_user_email_cache = {}

def get_user_email(user_id):
    """
    Try to resolve a GitLab user's email from their user ID.
    Falls back to None silently if the token doesn't have permission.
    Results are cached for the lifetime of the current process/sync run.
    """
    if not user_id:
        return None

    if user_id in _user_email_cache:
        return _user_email_cache[user_id]

    try:
        settings = frappe.get_single("GitLab Settings")
        url = f"{settings.gitlab_url}/api/v4/users/{user_id}"
        response = requests.get(url, headers=get_gitlab_headers(), timeout=10)

        if response.status_code == 200:
            data = response.json()
            # GitLab returns public_email if set, otherwise email (admin only)
            email = data.get("public_email") or data.get("email") or None
            _user_email_cache[user_id] = email
            return email
    except Exception:
        pass

    _user_email_cache[user_id] = None
    return None

def get_all_projects(page=1, per_page=100):
    settings = frappe.get_single("GitLab Settings")
    
    all_projects = []
    current_page = page

    while True:
        url = f"{settings.gitlab_url}/api/v4/projects?page={current_page}&per_page={per_page}&order_by=id&sort=asc"
        
        response = requests.request("GET", url, headers=get_gitlab_headers())
        response.raise_for_status()
        data = response.json()
        if not data:
            break
            
        all_projects.extend(data)
        
        total_pages = int(response.headers.get("X-Total-Pages", 1))
        if current_page >= total_pages:
            break
        current_page += 1

    return all_projects

def get_all_groups(page=1, per_page=100):
    settings = frappe.get_single("GitLab Settings")
    url = f"{settings.gitlab_url}/api/v4/groups?all_available=true&page={page}&per_page={per_page}"
    
    response = requests.request("GET", url, headers=get_gitlab_headers())

    response.raise_for_status()
    return response.json()

@frappe.whitelist()
def sync_gitlab_labels():
    settings = frappe.get_single("GitLab Settings")

    if not settings.gitlab_url:
        frappe.throw("GitLab URL not set")

    headers = get_gitlab_headers()

    projects = frappe.get_all(
        "GitLab Project",
        fields=["name", "project_id"]
    )

    total_synced = 0

    for project in projects:
        try:
            page = 1

            while True:
                url = f"{settings.gitlab_url}/api/v4/projects/{project.project_id}/labels?page={page}&per_page=100"

                resp = requests.get(url, headers=headers)

                if resp.status_code != 200:
                    frappe.log_error(resp.text, "GitLab Label Sync Error")
                    break

                labels = resp.json()

                if not labels:
                    break

                for label in labels:
                    label_name = label.get("name")

                    # Check by label name instead of ID
                    existing = frappe.db.get_value(
                        "GitLab Labels",
                        {
                            "name1": label_name,
                        },
                        "name"
                    )

                    data = {
                        "doctype": "GitLab Labels",
                        "label_id": label.get("id"),
                        "name1": label_name,
                        "text_color": label.get("text_color"),
                        "color": label.get("color"),
                        "priority": label.get("priority"),
                    }

                    if existing:
                        doc = frappe.get_doc("GitLab Labels", existing)

                        # Optional:
                        # only update empty fields
                        doc.label_id = doc.label_id or data["label_id"]
                        doc.text_color = doc.text_color or data["text_color"]
                        doc.color = doc.color or data["color"]
                        doc.priority = doc.priority or data["priority"]

                        doc.save(ignore_permissions=True)

                    else:
                        doc = frappe.get_doc(data)
                        doc.insert(ignore_permissions=True)

                    total_synced += 1

                page += 1

        except Exception:
            frappe.log_error(frappe.get_traceback(), "GitLab Label Sync Failed")

    frappe.db.commit()

    return f"{total_synced} labels synced successfully"

@frappe.whitelist()
def sync_groups_only():
    groups = get_all_groups()

    # Step 1: FEtch existing group_ids from DB
    existing_groups = frappe.get_all("GitLab Group", fields=["group_id"])
    existing_group_ids = {g.group_id for g in existing_groups}

    new_count = 0

    for group in groups:
        # Step 2: Only new groups process 
        if group["id"] in existing_group_ids:
            continue

        doc = frappe.new_doc("GitLab Group")
        doc.group_id = group["id"]
        doc.title = group["name"]
        doc.path = group["path"]
        doc.full_path = group["full_path"]
        doc.web_url = group["web_url"]

        doc.save(ignore_permissions=True)
        new_count += 1

    frappe.db.commit()

    return f"{new_count} new groups synced successfully"


def get_issues_for_project(project_id, updated_after=None, state="all"):
    settings = frappe.get_single("GitLab Settings")
    base_url = f"{settings.gitlab_url}/api/v4/projects/{project_id}/issues"

    all_issues = []
    page = 1
    per_page = 100

    while True:
        params = {
            "state": state,
            "per_page": per_page,
            "page": page
        }

        if updated_after:
            params["updated_after"] = updated_after

        response = requests.get(base_url, headers=get_gitlab_headers(), params=params)
        response.raise_for_status()

        issues = response.json()
        if not issues:
            break

        all_issues.extend(issues)
        page += 1

    return all_issues


def mark_issues_deleted_in_gitlab(project_name, fetched_iids):
    """GitLab sends no webhook when an issue is deleted, so after a full fetch
    flag every local issue of the project that GitLab no longer returns, and
    clear the flag on any that came back."""
    if not fetched_iids:
        # An empty fetch is far more likely a token/API problem than a project
        # whose issues were all deleted
        return

    iids = tuple(str(iid) for iid in fetched_iids)
    frappe.db.sql(
        """
        UPDATE `tabGitLab Issue` SET deleted_in_gitlab = 0
        WHERE gitlab_project = %s AND deleted_in_gitlab = 1 AND issue_id IN %s
        """,
        (project_name, iids),
    )

    missing = frappe.get_all(
        "GitLab Issue",
        filters={"gitlab_project": project_name, "deleted_in_gitlab": 0, "issue_id": ["not in", iids]},
        pluck="name",
    )
    if not missing:
        return

    total = frappe.db.count("GitLab Issue", {"gitlab_project": project_name, "deleted_in_gitlab": 0})
    if len(missing) > total / 2:
        frappe.log_error(
            title="GitLab Deleted Issue Check Skipped",
            message=f"Project: {project_name}, {len(missing)} of {total} issues missing from GitLab. Not flagged.",
        )
        return

    frappe.db.sql(
        "UPDATE `tabGitLab Issue` SET deleted_in_gitlab = 1 WHERE name IN %s",
        (tuple(missing),),
    )


def get_issue_for_project(project_id, issue_iid):
    settings = frappe.get_single("GitLab Settings")
    base_url = settings.gitlab_url.rstrip("/")
    response = requests.get(
        f"{base_url}/api/v4/projects/{project_id}/issues/{issue_iid}",
        headers=get_gitlab_headers(),
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def _get_issue_timestamp_fields(issue):
    created_at = _parse_gitlab_datetime(issue.get("created_at"))
    closed_at = _parse_gitlab_datetime(issue.get("closed_at"))
    return {
        "created_at": created_at,
        "closed_at": closed_at,
        # aging_days is an Int column (NOT NULL in DB), so use 0 for open issues
        "aging_days": (closed_at.date() - created_at.date()).days if (closed_at and created_at) else 0,
    }


def _get_issue_time_fields(issue):
	"""Time estimate and time spent in hours (#1985), from the REST issue (`time_stats`) or a
	webhook payload (top-level seconds). Keys GitLab did not send are left out, so a payload
	without time tracking never overwrites stored values with 0."""
	stats = issue.get("time_stats") or issue
	fields = {}
	if stats.get("time_estimate") is not None:
		fields["time_estimate_hours"] = round((stats.get("time_estimate") or 0) / 3600, 2)
	if stats.get("total_time_spent") is not None:
		fields["time_spent_hours"] = round((stats.get("total_time_spent") or 0) / 3600, 2)
	return fields


def _normalize_issue_text(value):
    """Keep text storage format stable so form editors don't mark docs dirty on load."""
    if value is None:
        return ""
    return str(value).replace("\r\n", "\n").replace("\r", "\n")


def get_issue_parent(project_path, issue_iid):
    """
    Fetch parent issue for a given issue using GraphQL
    """
    settings = frappe.get_single("GitLab Settings")
    graphql_url = f"{settings.gitlab_url}/api/graphql"
    
    query = """
    query GetWorkItemWithParent($projectPath: ID!, $iid: String!) {
      namespace(fullPath: $projectPath) {
        workItem(iid: $iid) {
          id
          widgets {
            __typename
            ... on WorkItemWidgetHierarchy {
              parent {
                id
                title
                iid
                webUrl
              }
            }
          }
        }
      }
    }
    """
    
    payload = {
        "query": query,
        "variables": {
            "projectPath": project_path,
            "iid": str(issue_iid)
        }
    }
    
    headers = {
        "Content-Type": "application/json",
        "PRIVATE-TOKEN": get_decrypted_password("GitLab Settings", "GitLab Settings", "access_token")
    }
    
    try:
        response = requests.post(graphql_url, json=payload, headers=headers)
        response.raise_for_status()
        data = response.json()
        
        # Check for GraphQL errors
        if "errors" in data:
            frappe.log_error(
                title="GitLab GraphQL Error",
                message=f"Issue IID: {issue_iid}, Errors: {data['errors']}"
            )
            return None
        
        # Extract work item data
        work_item = data.get("data", {}).get("namespace", {}).get("workItem")
        if not work_item:
            return None
        
        # Find hierarchy widget and extract parent
        for widget in work_item.get("widgets", []):
            if widget.get("__typename") == "WorkItemWidgetHierarchy":
                parent = widget.get("parent")
                if parent:
                    return {
                        "title": parent.get("title"),
                        "iid": parent.get("iid"),
                        "web_url": parent.get("webUrl")
                    }
                break
        
        return None
        
    except Exception as e:
        frappe.log_error(
            title="GitLab Parent Fetch Error",
            message=f"Project: {project_path}, Issue IID: {issue_iid}, Error: {str(e)}"
        )
        return None


def get_label_events_for_project_issue(project_id, issue_iid):
    """Fetch every label add/remove event GitLab recorded for this issue via its
    Resource Label Events API — lets us find exactly when a label was first
    added straight from GitLab, without depending on our webhook having caught
    it live."""
    settings = frappe.get_single("GitLab Settings")
    base_url = settings.gitlab_url.rstrip("/")
    headers = get_gitlab_headers()

    events = []
    page = 1
    while True:
        resp = requests.get(
            f"{base_url}/api/v4/projects/{project_id}/issues/{issue_iid}/resource_label_events",
            headers=headers,
            params={"per_page": 100, "page": page},
            timeout=30,
        )
        if resp.status_code != 200:
            break

        data = resp.json()
        if not data:
            break

        events.extend(data)
        page += 1

    return events


def _labels_contain(labels, target_label):
    """Case-insensitive membership check. GitLab Settings' trigger label is
    free-typed (a Data field, not a Link to GitLab Labels), so a casing
    mismatch against the real GitLab label (e.g. "working" vs "Working")
    would otherwise make every comparison below silently never match."""
    target = (target_label or "").strip().lower()
    return any((label or "").strip().lower() == target for label in labels)


def _find_label_added_at(label_events, label_name):
    """Earliest time GitLab recorded `label_name` being added to the issue."""
    added_at = [
        _parse_gitlab_datetime(event.get("created_at"))
        for event in label_events
        if event.get("action") == "add"
        and _labels_contain([(event.get("label") or {}).get("name")], label_name)
    ]
    added_at = [dt for dt in added_at if dt]
    return min(added_at) if added_at else None


def sync_cycle_start_label_from_gitlab(issue_doc_name):
    """Fill Cycle Start Label Set At straight from GitLab's Resource Label Events
    API instead of waiting on a webhook to catch the label being added — covers
    issues a webhook never reached (e.g. develop, where GitLab can't reach our
    webhook URL) and issues that already carried the trigger label before we
    started tracking it. Leaves an already-set value untouched."""
    trigger_label = frappe.db.get_single_value("GitLab Settings", "cycle_time_trigger_label")
    if not trigger_label:
        return False

    issue = frappe.db.get_value(
        "GitLab Issue",
        issue_doc_name,
        ["issue_id", "gitlab_project", "cycle_start_label_set_at"],
        as_dict=True,
    )
    if not issue or issue.cycle_start_label_set_at:
        return False

    project_id = frappe.db.get_value("GitLab Project", issue.gitlab_project, "project_id")
    if not project_id:
        return False

    events = get_label_events_for_project_issue(project_id, issue.issue_id)
    added_at = _find_label_added_at(events, trigger_label)
    if not added_at:
        return False

    _set_gitlab_issue_value_with_retry(issue_doc_name, {"cycle_start_label_set_at": added_at})
    sync_cycle_time_start(issue_doc_name)
    return True


# Wider than the 2-hourly sync interval so one failed run doesn't leave a gap
_LABEL_LEDGER_RECENT_WINDOW = timedelta(hours=6)


def _sync_label_ledger_safely(issue_doc_name, issue):
    """Regular-sync safety net for the GitLab Issue Label Ledger. The GitLab
    calls run as their own background job so they never stretch this sync past
    its timeout, and a failure is logged on its own so the issue still syncs."""
    from phamos.gitlab_integration.label_ledger import (
        enqueue_issue_label_ledger_sync,
        label_ledger_needs_sync,
    )

    # GitLab timestamps are UTC, so compare against UTC now
    updated_at = _parse_gitlab_datetime(issue.get("updated_at"))
    recently_updated = bool(
        updated_at and updated_at >= datetime.utcnow() - _LABEL_LEDGER_RECENT_WINDOW
    )

    try:
        if label_ledger_needs_sync(issue_doc_name, issue.get("labels", []), recently_updated):
            enqueue_issue_label_ledger_sync(issue_doc_name, source="Sync")
    except Exception:
        frappe.log_error(frappe.get_traceback(), f"Label Ledger Sync Failed - {issue_doc_name}")


def get_milestones_for_project(project_id):
    settings = frappe.get_single("GitLab Settings")
    base_url = settings.gitlab_url.rstrip("/")

    headers = get_gitlab_headers()
    milestones = []
    page = 1

    while True:
        url = f"{base_url}/api/v4/projects/{project_id}/milestones"
        params = {"per_page": 100, "page": page}
        response = requests.get(url, headers=headers, params=params)

        if response.status_code != 200:
            break

        data = response.json()
        if not data:
            break

        milestones.extend(data)
        page += 1

    return milestones


@frappe.whitelist()
def sync_projects_only():
    projects = get_all_projects()

    for project in projects:
        # 1. Create / Update GitLab Project
        existing = frappe.db.exists("GitLab Project", {"project_id": project["id"]})
        if existing:
            doc = frappe.get_doc("GitLab Project", existing)
        else:
            doc = frappe.new_doc("GitLab Project")
            doc.project_id = project["id"]

        doc.title = project["name"]
        doc.namespace = project.get("path_with_namespace")
        doc.web_url = project["web_url"]
        namespace = project.get("namespace", {})
        if namespace.get("kind") == "group":
            group_name = frappe.db.get_value("GitLab Group", {"group_id": namespace["id"]}, "name")
            doc.group = group_name or None
        else:
            doc.group = None
        doc.save(ignore_permissions=True)

    frappe.db.commit()
    return "Projects synced successfully"

@frappe.whitelist()
def sync_all_issues():
    projects = frappe.get_all(
        "GitLab Project",
        fields=["name", "project_id", "last_synced", "title", "namespace"]
    )
    trigger_label = frappe.db.get_single_value("GitLab Settings", "cycle_time_trigger_label")

    for project in projects:
        try:
            # ── Full fetch (no last_synced)
            issues = get_issues_for_project(project["project_id"])
            project_path = project.get("namespace") or None
            issue_map = {}

            # ── Step 1: Fetched issues iids (include assigned + unassigned issues)
            fetched_iids = {str(issue["iid"]) for issue in issues}


            # ── Step 3: Upsert all fetched (opened) issues ──
            for issue in issues:
                try:
                    milestone_id = (
                        issue.get("milestone", {}).get("id")
                        if issue.get("milestone") else None
                    )
                    milestone_name = None
                    if milestone_id and project["name"]:
                        milestone_name = frappe.db.get_value(
                            "GitLab Milestones",
                            {"milestone_id": milestone_id, "gitlab_project": project["name"]},
                            "name"
                        )
                        if not milestone_name:
                            milestone_doc = frappe.new_doc("GitLab Milestones")
                            milestone_doc.milestone_id = milestone_id
                            milestone_doc.gitlab_project = project["name"]
                            milestone_doc.save(ignore_permissions=True)
                            milestone_name = milestone_doc.name

                    existing_issue = frappe.db.exists(
                        "GitLab Issue",
                        {"issue_id": str(issue["iid"]), "gitlab_project": project["name"]}
                    )

                    assignee_data = issue.get("assignee") or {}
                    assignee_name = assignee_data.get("name", "")
                    assignee_username = assignee_data.get("username", "")
                    assignee_id = assignee_data.get("id")
                    assignee_email = get_user_email(assignee_id) if assignee_id else ""

                    fields = {
                        "title": _normalize_issue_text(issue.get("title", "")),
                        "description": _normalize_issue_text(issue.get("description", "")),
                        "state": issue["state"],
                        "due_date": issue.get("due_date") or None,
                        "assignee": assignee_name,
                        "assignee_email": assignee_email or "",
                        "gitlab_username": assignee_username,
                        "issue_url": issue["web_url"],
                        "labels": ", ".join(issue.get("labels", [])),
                    }
                    fields.update(_get_issue_timestamp_fields(issue))
                    fields.update(_get_issue_time_fields(issue))
                    if milestone_name:
                        fields["gitlab_milestone"] = milestone_name

                    if existing_issue:
                        gitlab_issue_doc = frappe.get_doc("GitLab Issue", existing_issue)
                        gitlab_issue_doc.update(fields)
                        gitlab_issue_doc.save(ignore_permissions=True)
                        issue_map[str(issue["iid"])] = existing_issue
                    else:
                        gitlab_issue_doc = frappe.new_doc("GitLab Issue")
                        gitlab_issue_doc.update(fields)
                        gitlab_issue_doc.update({
                            "issue_id": str(issue["iid"]),
                            "gitlab_project": project["name"],
                        })
                        gitlab_issue_doc.save(ignore_permissions=True)
                        issue_map[str(issue["iid"])] = gitlab_issue_doc.name

                    if trigger_label and not gitlab_issue_doc.cycle_start_label_set_at:
                        # Don't gate on the label still being in the issue's current
                        # labels — it's often been replaced by a later-stage label
                        # (e.g. "Ready for Production") by the time we re-sync, but
                        # GitLab's label event history still has the original add.
                        sync_cycle_start_label_from_gitlab(gitlab_issue_doc.name)

                    _sync_label_ledger_safely(gitlab_issue_doc.name, issue)

                except Exception as ex:
                    frappe.log_error(
                        title="GitLab Issue Sync Error",
                        message=(
                            f"Project: {project.get('title')}, "
                            f"Issue IID: {issue.get('iid')}, "
                            f"Error: {str(ex)}"
                        )
                    )

            # ── Step 4: Parent linking ──
            for issue in issues:
                try:
                    issue_doc_name = issue_map.get(str(issue["iid"]))
                    if not issue_doc_name or not project_path:
                        continue

                    parent_info = get_issue_parent(project_path, issue["iid"])
                    if parent_info and parent_info.get("iid"):
                        parent_iid = str(parent_info["iid"])
                        parent_doc_name = issue_map.get(parent_iid)
                        if parent_doc_name:
                            gitlab_issue_doc = frappe.get_doc("GitLab Issue", issue_doc_name)
                            gitlab_issue_doc.parent_issue = parent_doc_name
                            gitlab_issue_doc.save(ignore_permissions=True)

                except Exception as ex:
                    frappe.log_error(
                        title="GitLab Parent Link Error",
                        message=(
                            f"Project: {project.get('title')}, "
                            f"Issue IID: {issue.get('iid')}, "
                            f"Error: {str(ex)}"
                        )
                    )

            mark_issues_deleted_in_gitlab(project["name"], fetched_iids)

            # ── Step 5: Update last_synced ──
            project_doc = frappe.get_doc("GitLab Project", project["name"])
            project_doc.last_synced = now_datetime()
            project_doc.save(ignore_permissions=True)
            frappe.db.commit()

        except Exception as ex:
            frappe.db.rollback()
            frappe.log_error(
                title="GitLab Project Sync Error",
                message=f"Project: {project.get('title')}, Error: {str(ex)}"
            )

    return "Issues synced successfully"

@frappe.whitelist()
def sync_issues_for_project(project_name):
    project = frappe.get_value(
        "GitLab Project",
        project_name,
        ["name", "project_id", "title", "namespace"],
        as_dict=True
    )

    if not project:
        frappe.throw("Project not found")

    try:
        issues = get_issues_for_project(project.project_id)
        project_path = project.namespace or None
        issue_map = {}
        trigger_label = frappe.db.get_single_value("GitLab Settings", "cycle_time_trigger_label")

        # Include assigned + unassigned issues to keep all GitLab issues in sync.
        fetched_iids = {str(issue["iid"]) for issue in issues}


        # Create / Update issues
        for issue in issues:
            try:
                milestone_id = (
                    issue.get("milestone", {}).get("id")
                    if issue.get("milestone") else None
                )

                milestone_name = None

                if milestone_id:
                    milestone_name = frappe.db.get_value(
                        "GitLab Milestones",
                        {
                            "milestone_id": milestone_id,
                            "gitlab_project": project.name
                        },
                        "name"
                    )

                existing_issue = frappe.db.exists(
                    "GitLab Issue",
                    {
                        "issue_id": str(issue["iid"]),
                        "gitlab_project": project.name
                    }
                )

                assignee_data = issue.get("assignee") or {}
                assignee_id = assignee_data.get("id")

                fields = {
                    "title": _normalize_issue_text(issue.get("title", "")),
                    "description": _normalize_issue_text(issue.get("description", "")),
                    "state": issue["state"],
                    "due_date": issue.get("due_date") or None,
                    "assignee": assignee_data.get("name", ""),
                    "assignee_email": get_user_email(assignee_id) if assignee_id else "",
                    "gitlab_username": assignee_data.get("username", ""),
                    "issue_url": issue["web_url"],
                    "labels": ", ".join(issue.get("labels", [])),
                }
                fields.update(_get_issue_timestamp_fields(issue))
                fields.update(_get_issue_time_fields(issue))

                if milestone_name:
                    fields["gitlab_milestone"] = milestone_name

                if existing_issue:
                    doc = frappe.get_doc("GitLab Issue", existing_issue)
                    doc.update(fields)
                    doc.save(ignore_permissions=True)
                    issue_map[str(issue["iid"])] = doc.name
                else:
                    doc = frappe.new_doc("GitLab Issue")
                    doc.update(fields)
                    doc.issue_id = str(issue["iid"])
                    doc.gitlab_project = project.name
                    doc.save(ignore_permissions=True)
                    issue_map[str(issue["iid"])] = doc.name

                if trigger_label and not doc.cycle_start_label_set_at:
                    # Don't gate on the label still being in the issue's current
                    # labels — it's often been replaced by a later-stage label
                    # (e.g. "Ready for Production") by the time we re-sync, but
                    # GitLab's label event history still has the original add.
                    sync_cycle_start_label_from_gitlab(doc.name)

                _sync_label_ledger_safely(doc.name, issue)

            except Exception:
                frappe.log_error(
                    frappe.get_traceback(),
                    f"GitLab Issue Sync Error - {project.title}"
                )

        # Parent linking
        for issue in issues:
            try:
                issue_doc_name = issue_map.get(str(issue["iid"]))

                if not issue_doc_name or not project_path:
                    continue

                parent_info = get_issue_parent(project_path, issue["iid"])

                if parent_info and parent_info.get("iid"):
                    parent_doc_name = issue_map.get(str(parent_info["iid"]))

                    if parent_doc_name:
                        doc = frappe.get_doc("GitLab Issue", issue_doc_name)
                        doc.parent_issue = parent_doc_name
                        doc.save(ignore_permissions=True)

            except Exception:
                frappe.log_error(
                    frappe.get_traceback(),
                    f"GitLab Parent Link Error - {project.title}"
                )

        mark_issues_deleted_in_gitlab(project.name, fetched_iids)

        frappe.db.set_value(
            "GitLab Project",
            project.name,
            "last_synced",
            now_datetime()
        )

        frappe.db.commit()

        return f"Issues synced successfully for {project.title}"

    except Exception:
        frappe.db.rollback()
        frappe.log_error(
            frappe.get_traceback(),
            f"GitLab Project Sync Error - {project.title}"
        )
        frappe.throw("Failed to sync issues")

@frappe.whitelist()
def sync_gitlab_milestones():
    projects = get_all_projects()

    for project in projects:
        existing_project = frappe.db.exists(
            "GitLab Project",
            {"project_id": project["id"]}
        )
        if not existing_project:
            continue

        milestones = get_milestones_for_project(project["id"])

        for milestone in milestones:
            try:
                existing_milestone = frappe.db.get_value(
                    "GitLab Milestones",
                    {
                        "milestone_id": int(milestone["id"]),
                        "gitlab_project": existing_project
                    },
                    "name"
                )

                if existing_milestone:
                    doc = frappe.get_doc("GitLab Milestones", existing_milestone)
                else:
                    doc = frappe.new_doc("GitLab Milestones")
                    doc.milestone_id   = int(milestone["id"])
                    doc.gitlab_project = existing_project
                    # Use project+milestone_id as name to avoid title collisions across projects
                    doc.name = f"{existing_project}-{milestone['id']}"

                doc.milestone_iid  = int(milestone["iid"])
                doc.title          = milestone["title"]
                doc.description    = milestone.get("description") or ""
                doc.state          = milestone["state"]
                doc.start_date     = milestone.get("start_date") or None
                doc.due_date       = milestone.get("due_date") or None
                doc.expired        = 1 if milestone.get("expired") else 0
                doc.web_url        = milestone.get("web_url") or ""
                doc.save(ignore_permissions=True)

            except Exception as ex:
                # Roll back the failed statement so the transaction stays usable
                frappe.db.rollback()
                frappe.log_error(
                    title="GitLab Milestone Sync Error",
                    message=(
                        f"Project: {project.get('name')}, "
                        f"Milestone ID: {milestone.get('id')}, "
                        f"Error: {str(ex)}"
                    )
                )

    frappe.db.commit()
    return "Milestones synced successfully"

@frappe.whitelist()
def register_webhooks_for_all_projects():
    settings = frappe.get_single("GitLab Settings")
    
    if not settings.gitlab_url:
        frappe.throw("GitLab URL not set")

    # Webhook secret get 
    try:
        webhook_secret = get_decrypted_password(
            "GitLab Settings", "GitLab Settings", "webhook_secret"
        )
    except Exception:
        webhook_secret = None

    # Webhook receiver URL — ngrok/server URL 
    webhook_url = f"{settings.webhook_base_url}/api/method/phamos.gitlab_integration.gitlab_utils.gitlab_webhook_receiver"

    headers = get_gitlab_headers()
    projects = frappe.get_all(
        "GitLab Project",
        fields=["name", "project_id", "title"]
    )

    results = []

    for project in projects:
        try:
            project_id = project["project_id"]

            # ── Step 1: Existing webhooks check (duplicate avoid) ──
            existing_url = f"{settings.gitlab_url}/api/v4/projects/{project_id}/hooks"
            existing_resp = requests.get(existing_url, headers=headers)
            existing_hooks = existing_resp.json() if existing_resp.status_code == 200 else []

            existing_hook = next(
                (hook for hook in existing_hooks if hook.get("url") == webhook_url),
                None,
            )

            if existing_hook:
                if existing_hook.get("note_events") and existing_hook.get("merge_requests_events"):
                    results.append(f"⏭ {project['title']} — already registered")
                    continue
                # Hook exists from before Note or Merge Request Hook support (#1977) — enable them.
                update_resp = requests.put(
                    f"{existing_url}/{existing_hook['id']}",
                    json={"note_events": True, "merge_requests_events": True, "enable_ssl_verification": False},
                    headers=headers,
                )
                if update_resp.status_code == 200:
                    results.append(f"🔄 {project['title']} — enabled note and merge request events on existing webhook")
                else:
                    results.append(f"❌ {project['title']} — failed to enable note and merge request events: {update_resp.text}")
                continue

            # ── Step 2: Webhook register ──
            payload = {
                "url": webhook_url,
                "issues_events": True,
                "note_events": True,
                "merge_requests_events": True,
                "enable_ssl_verification": False,
            }

            if webhook_secret:
                payload["token"] = webhook_secret

            resp = requests.post(existing_url, json=payload, headers=headers)

            if resp.status_code == 201:
                results.append(f"✅ {project['title']} — webhook registered")
            else:
                results.append(f"❌ {project['title']} — failed: {resp.text}")

        except Exception as ex:
            results.append(f"❌ {project['title']} — error: {str(ex)}")

    return "\n".join(results)

@frappe.whitelist()
def sync_gitlab_data():
    """
    Full sync in order: projects → milestones → issues.
    This is what the Dev Action Panel sync button calls.
    """
    try:
        sync_projects_only()
        sync_gitlab_milestones()
        sync_all_issues()
        sync_gitlab_releases()
        # merge requests for the Team Cockpit (#1977), in a job of their own
        from phamos.gitlab_integration.merge_requests import sync_all_merge_requests_background

        sync_all_merge_requests_background()
    except Exception:
        # a warning on the Phriend of the warning role (#2012); the job still fails as before
        from phamos.phriend import events as phriend_events

        phriend_events.gitlab_sync_failed()
        raise
    return "Sync complete"


@frappe.whitelist()
def sync_gitlab_data_background():
    frappe.enqueue(
        method="phamos.gitlab_integration.gitlab_utils.sync_gitlab_data",
        queue="long",
        timeout=60 * 60,
        is_async=True
    )
    return {
        "status": "queued",
        "message": "GitLab sync queued as background job",
    }



@frappe.whitelist(allow_guest=True)
def gitlab_webhook_receiver():
    settings = frappe.get_single("GitLab Settings")
    
    try:
        expected_secret = get_decrypted_password(
            "GitLab Settings", "GitLab Settings", "webhook_secret"
        )
    except Exception:
        expected_secret = None

    if expected_secret:
        incoming_token = frappe.request.headers.get("X-Gitlab-Token", "")
        if incoming_token != expected_secret:
            frappe.response.http_status_code = 401
            return {"error": "Unauthorized"}

    try:
        payload = json.loads(frappe.request.data)
    except Exception:
        frappe.response.http_status_code = 400
        return {"error": "Invalid JSON"}

    event_type = frappe.request.headers.get("X-Gitlab-Event", "")

    if event_type not in ("Issue Hook", "Note Hook", "Merge Request Hook"):
        return {"status": "ignored", "event": event_type}

    try:
        if event_type == "Issue Hook":
            _handle_issue_webhook(payload)
        elif event_type == "Merge Request Hook":
            from phamos.gitlab_integration.merge_requests import handle_merge_request_webhook

            handle_merge_request_webhook(payload)
        else:
            _handle_note_webhook(payload)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "GitLab Webhook Error")
        frappe.response.http_status_code = 500
        return {"error": "Internal error"}

    return {"status": "ok"}


def _handle_issue_webhook(payload):
   
    action        = payload.get("object_attributes", {}).get("action")
    issue_attrs   = payload.get("object_attributes", {})
    project_info  = payload.get("project", {})
    gl_project_id = project_info.get("id")

    project_doc_name = frappe.db.get_value(
        "GitLab Project",
        {"project_id": gl_project_id},
        "name"
    )

    if not project_doc_name:
        frappe.log_error(
            title="GitLab Webhook - Unknown Project",
            message=f"Project ID {gl_project_id} not found in GitLab Project doctype."
        )
        return

    project_doc = frappe.get_doc("GitLab Project", project_doc_name)

    # Always cast iid to string to avoid type mismatch with DB
    issue_iid = str(issue_attrs.get("iid"))

    if action == "delete":
        existing = frappe.db.get_value(
            "GitLab Issue",
            {"issue_id": issue_iid, "gitlab_project": project_doc_name},
            "name"
        )
        if existing:
            # Flag instead of delete: timesheets and other records link to the issue
            frappe.db.set_value("GitLab Issue", existing, "deleted_in_gitlab", 1, update_modified=False)
            frappe.db.commit()
        return

    # ── CREATE / UPDATE / CLOSE / REOPEN ─────────────────────────────────
    milestone_name = _resolve_milestone_from_webhook(issue_attrs, project_doc_name)

    assignee_name     = ""
    assignee_username = ""
    assignee_email    = ""

    assignees = payload.get("assignees", [])
    if assignees:
        first = assignees[0]
        assignee_name     = first.get("name", "")
        assignee_username = first.get("username", "")
        assignee_id       = first.get("id")
        assignee_email    = get_user_email(assignee_id) or ""

    labels_list = [lbl.get("title", "") for lbl in payload.get("labels", [])]
    labels_str  = ", ".join(filter(None, labels_list))

    state = issue_attrs.get("state", "opened")
    timestamp_data = _get_issue_timestamp_fields(issue_attrs)
    if state == "closed" and not timestamp_data.get("closed_at"):
        try:
            issue_detail = get_issue_for_project(gl_project_id, issue_iid)
            timestamp_data.update(_get_issue_timestamp_fields(issue_detail))
        except Exception:
            frappe.log_error(
                frappe.get_traceback(),
                f"GitLab Issue Timestamp Fetch Failed - {project_doc.title}"
            )

    data = {
        "title"          : _normalize_issue_text(issue_attrs.get("title", "")),
        "description"    : _normalize_issue_text(issue_attrs.get("description", "")),
        "state"          : state,
        "due_date"       : issue_attrs.get("due_date") or None,
        "assignee"       : assignee_name,
        "assignee_email" : assignee_email,
        "gitlab_username": assignee_username,
        "issue_url"      : issue_attrs.get("url", ""),
        "labels"         : labels_str,
        "gitlab_milestone": milestone_name,
        "deleted_in_gitlab": 0,
    }
    data.update(timestamp_data)
    data.update(_get_issue_time_fields(issue_attrs))

    existing = frappe.db.get_value(
        "GitLab Issue",
        {"issue_id": issue_iid, "gitlab_project": project_doc_name},
        "name"
    )

    if existing:
        # Detect newly added prod labels before overwriting the labels field
        _stamp_prod_labels_on_change(existing, labels_list)
        _stamp_cycle_start_label_on_change(existing, labels_list)
        # use set_value to avoid TimestampMismatchError on concurrent webhooks
        _set_gitlab_issue_value_with_retry(existing, data)
    else:
        try:
            doc = frappe.new_doc("GitLab Issue")
            doc.update(data)
            doc.issue_id       = issue_iid
            doc.gitlab_project = project_doc_name
            # Stamp prod label timestamps for a brand-new issue
            _stamp_prod_labels_initial(doc, labels_list)
            _stamp_cycle_start_label_initial(doc, labels_list)
            doc.insert(ignore_permissions=True)
            if doc.cycle_start_label_set_at:
                sync_cycle_time_start(doc.name)
            _try_link_parent_from_webhook(
                doc.name,
                project_doc.namespace,
                issue_iid
            )
        except frappe.DuplicateEntryError:
            frappe.db.rollback()
            existing = frappe.db.get_value(
                "GitLab Issue",
                {"issue_id": issue_iid, "gitlab_project": project_doc_name},
                "name"
            )
            if existing:
                _stamp_prod_labels_on_change(existing, labels_list)
                _stamp_cycle_start_label_on_change(existing, labels_list)
                _set_gitlab_issue_value_with_retry(existing, data)

    # No labels_list guard — removing the last label must still close its ledger row
    if action == "open" or "labels" in (payload.get("changes") or {}):
        from phamos.gitlab_integration.label_ledger import enqueue_issue_label_ledger_sync

        issue_doc_name = frappe.db.get_value(
            "GitLab Issue",
            {"issue_id": issue_iid, "gitlab_project": project_doc_name},
            "name"
        )
        if issue_doc_name:
            enqueue_issue_label_ledger_sync(issue_doc_name)

    # A label change does not start CI on its own. This starts the
    # ai_issue_analysis job, which uses ANTHROPIC_API_KEY and GITLAB_API_TOKEN.
    from phamos.gitlab_integration.issue_analysis import enqueue_issue_analysis
    from phamos.gitlab_integration.issue_implement import enqueue_issue_implement
    from phamos.gitlab_integration.issue_plan import enqueue_issue_plan

    enqueue_issue_analysis(payload, labels_list, gl_project_id)
    enqueue_issue_plan(payload, labels_list, gl_project_id)
    enqueue_issue_implement(payload, labels_list, gl_project_id)

    frappe.db.commit()


_PROD_LABEL_FIELDS = {
    "Merged into Production": "merged_to_production_at",
    "Testing on Production": "testing_on_production_at",
}


def _stamp_prod_labels_on_change(issue_doc_name, new_labels_list):
    """Set timestamp fields when a prod label is newly added (not already stored)."""
    ts_fields = frappe.db.get_value(
        "GitLab Issue",
        issue_doc_name,
        ["labels", "merged_to_production_at", "testing_on_production_at"],
        as_dict=True,
    ) or {}
    old_labels = {l.strip() for l in (ts_fields.get("labels") or "").split(",") if l.strip()}
    new_labels = set(new_labels_list)
    now = now_datetime()

    updates = {}
    for label, field in _PROD_LABEL_FIELDS.items():
        if label in new_labels and label not in old_labels and not ts_fields.get(field):
            updates[field] = now

    if updates:
        frappe.db.set_value("GitLab Issue", issue_doc_name, updates, update_modified=False)


def _stamp_prod_labels_initial(doc, labels_list):
    """Set timestamp fields on a brand-new issue that already carries a prod label."""
    now = now_datetime()
    for label, field in _PROD_LABEL_FIELDS.items():
        if label in labels_list:
            setattr(doc, field, now)


def _stamp_cycle_start_label_on_change(issue_doc_name, new_labels_list):
    """Set cycle_start_label_set_at the first time the Cycle Time Trigger Label
    (GitLab Settings) is newly added to this issue, then resolve Cycle Time
    Started At from the Timesheet Records logged since."""
    trigger_label = frappe.db.get_single_value("GitLab Settings", "cycle_time_trigger_label")
    if not trigger_label:
        return

    ts_fields = frappe.db.get_value(
        "GitLab Issue", issue_doc_name, ["labels", "cycle_start_label_set_at"], as_dict=True
    ) or {}
    if ts_fields.get("cycle_start_label_set_at"):
        return

    old_labels = [l.strip() for l in (ts_fields.get("labels") or "").split(",") if l.strip()]

    if _labels_contain(new_labels_list, trigger_label) and not _labels_contain(old_labels, trigger_label):
        _set_gitlab_issue_value_with_retry(issue_doc_name, {"cycle_start_label_set_at": now_datetime()})
        sync_cycle_time_start(issue_doc_name)


def _stamp_cycle_start_label_initial(doc, labels_list):
    """Set cycle_start_label_set_at on a brand-new issue that already carries the
    Cycle Time Trigger Label (GitLab Settings)."""
    trigger_label = frappe.db.get_single_value("GitLab Settings", "cycle_time_trigger_label")
    if trigger_label and _labels_contain(labels_list, trigger_label):
        doc.cycle_start_label_set_at = now_datetime()


def _resolve_milestone_from_webhook(issue_attrs, project_doc_name):
   
    milestone_id = issue_attrs.get("milestone_id")
    if not milestone_id:
        return None

    milestone_name = frappe.db.get_value(
        "GitLab Milestones",
        {"milestone_id": int(milestone_id), "gitlab_project": project_doc_name},
        "name"
    )
    return milestone_name or None


def _try_link_parent_from_webhook(issue_doc_name, project_path, issue_iid):
   
    if not project_path:
        return
    try:
        parent_info = get_issue_parent(project_path, issue_iid)
        if parent_info and parent_info.get("iid"):
            parent_doc_name = frappe.db.get_value(
                "GitLab Issue",
                {"issue_id": str(parent_info["iid"])},
                "name"
            )
            if parent_doc_name:
                # ── FIX: set_value instead of get_doc + save ──
                frappe.db.set_value(
                    "GitLab Issue",
                    issue_doc_name,
                    "parent_issue",
                    parent_doc_name
                )
    except Exception:
        frappe.log_error(frappe.get_traceback(), "Webhook Parent Link Error")


def _parse_gitlab_datetime(value):
    if not value:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def _upsert_issue_comment(issue_doc_name, note_id, author, body, commented_at):
    """Create or update a single 'GitLab Issue Comment' row on a GitLab Issue."""
    existing_row = frappe.db.exists(
        "GitLab Issue Comment", {"note_id": note_id, "parent": issue_doc_name}
    )
    if existing_row:
        frappe.db.set_value(
            "GitLab Issue Comment",
            existing_row,
            {"author": author, "comment": body, "commented_at": commented_at},
        )
        return

    issue_doc = frappe.get_doc("GitLab Issue", issue_doc_name)
    issue_doc.append("comments", {
        "note_id": note_id,
        "author": author,
        "comment": body,
        "commented_at": commented_at,
    })
    issue_doc.save(ignore_permissions=True)


def _handle_note_webhook(payload):
    obj_attrs = payload.get("object_attributes", {})

    # Only care about comments on Issues, and skip system-generated notes
    # (e.g. "changed label to X", "closed") — those aren't real discussion.
    if obj_attrs.get("noteable_type") != "Issue" or obj_attrs.get("system"):
        return

    from phamos.gitlab_integration.issue_plan import enqueue_plan_from_note

    enqueue_plan_from_note(payload)

    project_info = payload.get("project", {})
    gl_project_id = project_info.get("id")
    project_doc_name = frappe.db.get_value(
        "GitLab Project", {"project_id": gl_project_id}, "name"
    )
    if not project_doc_name:
        return

    issue_info = payload.get("issue", {})
    issue_iid = str(issue_info.get("iid"))
    issue_doc_name = frappe.db.get_value(
        "GitLab Issue",
        {"issue_id": issue_iid, "gitlab_project": project_doc_name},
        "name",
    )
    if not issue_doc_name:
        return

    note_id = str(obj_attrs.get("id"))
    author = (payload.get("user") or {}).get("name", "")
    body = obj_attrs.get("note", "")
    commented_at = _parse_gitlab_datetime(obj_attrs.get("created_at")) or now_datetime()

    _upsert_issue_comment(issue_doc_name, note_id, author, body, commented_at)
    frappe.db.commit()


@frappe.whitelist()
def backfill_issue_comments(project_name=None):
    """
    One-off historical sync of non-system Issue comments via the GitLab API.
    Only needed for issues that existed before the Note Hook webhook was registered —
    new comments arrive live via _handle_note_webhook.
    """
    settings = frappe.get_single("GitLab Settings")
    base_url = settings.gitlab_url.rstrip("/")
    headers = get_gitlab_headers()

    filters = {"name": project_name} if project_name else {}
    projects = frappe.get_all("GitLab Project", filters=filters, fields=["name", "project_id"])

    synced = 0
    for project in projects:
        issues = frappe.get_all(
            "GitLab Issue",
            filters={"gitlab_project": project.name},
            fields=["name", "issue_id"],
        )
        for issue in issues:
            page = 1
            while True:
                resp = requests.get(
                    f"{base_url}/api/v4/projects/{project.project_id}/issues/{issue.issue_id}/notes",
                    headers=headers,
                    params={"per_page": 100, "page": page},
                    timeout=30,
                )
                if resp.status_code != 200:
                    break
                notes = resp.json()
                if not notes:
                    break

                for note in notes:
                    if note.get("system"):
                        continue
                    _upsert_issue_comment(
                        issue.name,
                        str(note["id"]),
                        (note.get("author") or {}).get("name", ""),
                        note.get("body", ""),
                        _parse_gitlab_datetime(note.get("created_at")),
                    )
                    synced += 1

                page += 1

            # Commit after each issue rather than only at the very end, so a
            # timeout/kill on a large backfill only loses the current issue's
            # progress instead of the whole run.
            frappe.db.commit()

    return f"{synced} comments synced"


@frappe.whitelist()
def backfill_issue_timestamps(project_name=None, limit=None):
    """
    One-off sync of created_at/closed_at for GitLab Issues already stored in ERPNext.
    New and closed issues are kept updated by the normal issue sync/webhook flow.
    """
    if project_name:
        projects = frappe.get_all(
            "GitLab Project",
            filters={"name": project_name},
            fields=["name", "project_id"],
        )
        if not projects:
            projects = frappe.get_all(
                "GitLab Project",
                filters={"title": project_name},
                fields=["name", "project_id"],
            )
    else:
        projects = frappe.get_all("GitLab Project", fields=["name", "project_id"])

    limit = int(limit) if limit else None
    synced = 0
    for project in projects:
        issues = frappe.get_all(
            "GitLab Issue",
            filters={"gitlab_project": project.name},
            fields=["name", "issue_id"],
            limit_page_length=limit,
        )
        for issue in issues:
            try:
                issue_detail = get_issue_for_project(project.project_id, issue.issue_id)
                updates = _get_issue_timestamp_fields(issue_detail)
                if issue_detail.get("state"):
                    updates["state"] = issue_detail.get("state")

                frappe.db.set_value(
                    "GitLab Issue",
                    issue.name,
                    updates,
                    update_modified=False,
                )
                synced += 1
            except Exception:
                frappe.log_error(
                    frappe.get_traceback(),
                    f"GitLab Issue Timestamp Backfill Failed - {project.name} #{issue.issue_id}"
                )

        frappe.db.commit()

    return f"{synced} issue timestamps synced"


@frappe.whitelist()
def backfill_cycle_start_labels(project_name=None, limit=None):
    """One-off historical fill of Cycle Start Label Set At (and the Cycle Time
    Started At it drives) straight from GitLab's Resource Label Events API —
    for issues where the trigger label was added before we ever had a webhook
    catching it live, e.g. on environments like develop where GitLab can't
    reach our webhook receiver. Going forward, sync_all_issues/
    sync_issues_for_project fill this in automatically on every sync, so this
    is only needed to catch up already-synced issues."""
    if project_name:
        projects = frappe.get_all(
            "GitLab Project",
            filters={"name": project_name},
            fields=["name", "project_id"],
        )
        if not projects:
            projects = frappe.get_all(
                "GitLab Project",
                filters={"title": project_name},
                fields=["name", "project_id"],
            )
    else:
        projects = frappe.get_all("GitLab Project", fields=["name", "project_id"])

    limit = int(limit) if limit else None
    synced = 0
    for project in projects:
        issues = frappe.get_all(
            "GitLab Issue",
            filters={
                "gitlab_project": project.name,
                "cycle_start_label_set_at": ["is", "not set"],
            },
            fields=["name"],
            limit_page_length=limit,
        )
        for issue in issues:
            try:
                if sync_cycle_start_label_from_gitlab(issue.name):
                    synced += 1
            except Exception:
                frappe.log_error(
                    frappe.get_traceback(),
                    f"Cycle Start Label Backfill Failed - {project.name} - {issue.name}"
                )

            # Commit after each issue rather than only per-project — each issue
            # can make a slow GitLab API call, and a project can have thousands
            # of issues, so holding one long-running transaction over all of
            # them was blocking unrelated schema migrations (metadata lock on
            # tables read via the joins in sync_cycle_time_start) for as long
            # as the backfill ran.
            frappe.db.commit()

    return f"{synced} issues backfilled with cycle start label"


def _backfill_cycle_start_labels_and_notify(project_name, notify_user):
    """Runs the backfill, then pushes a realtime summary to whoever triggered it —
    the background job's return value otherwise isn't visible anywhere in the UI."""
    result = backfill_cycle_start_labels(project_name)
    frappe.publish_realtime(event="show_alert", message=f"✅ {result}", user=notify_user)


@frappe.whitelist()
def backfill_cycle_start_labels_background(project_name=None):
    """UI-triggered async wrapper — with thousands of issues each needing their
    own GitLab API call, this can take far longer than a web request's timeout,
    so run it on the long queue. Notifies the triggering user via a realtime
    alert once done, since the job's return value otherwise isn't visible
    anywhere."""
    frappe.enqueue(
        method="phamos.gitlab_integration.gitlab_utils._backfill_cycle_start_labels_and_notify",
        queue="long",
        timeout=60 * 60,
        is_async=True,
        project_name=project_name,
        notify_user=frappe.session.user,
    )
    return {
        "status": "queued",
        "message": "Cycle start label backfill queued as background job",
    }


def _backfill_issue_comments_and_notify(project_name, notify_user):
    """Runs the backfill, then pushes a realtime summary to whoever triggered it —
    the background job's return value otherwise isn't visible anywhere in the UI."""
    result = backfill_issue_comments(project_name)
    frappe.publish_realtime(event="show_alert", message=f"✅ {result}", user=notify_user)


@frappe.whitelist()
def backfill_issue_comments_background(project_name=None):
    """UI-triggered async wrapper — backfilling all projects/issues can take
    long enough to exceed a web request's timeout, so run it on the long queue.
    Notifies the triggering user via a realtime alert once done, since the job's
    return value otherwise isn't visible anywhere."""
    frappe.enqueue(
        method="phamos.gitlab_integration.gitlab_utils._backfill_issue_comments_and_notify",
        queue="long",
        timeout=60 * 60,
        is_async=True,
        project_name=project_name,
        notify_user=frappe.session.user,
    )
    return {
        "status": "queued",
        "message": "Issue comment backfill queued as background job",
    }


# Releases (#1985) -----------------------------------------------------------------------------


def get_releases_for_project(project_id):
	"""All releases of a GitLab project, newest first, with their milestones."""
	settings = frappe.get_single("GitLab Settings")
	base_url = settings.gitlab_url.rstrip("/")
	headers = get_gitlab_headers()
	releases, page = [], 1
	while True:
		response = requests.get(
			f"{base_url}/api/v4/projects/{project_id}/releases",
			headers=headers,
			params={"per_page": 100, "page": page},
			timeout=60,
		)
		if response.status_code != 200:
			# 403/404/expired token: say so instead of returning a silently partial list
			raise frappe.ValidationError(
				f"GitLab answered {response.status_code} for the releases of project {project_id} (page {page})"
			)
		data = response.json()
		if not data:
			break
		releases.extend(data)
		page += 1
	return releases


def sync_gitlab_releases():
	"""Releases of every GitLab Project that belongs to an Implementation, with their milestones.

	Read-only: nothing is written back to GitLab. Planning happens in Implementation Release (#1986).
	Not whitelisted on purpose: it runs inside sync_gitlab_data (scheduler or the sync button).
	"""
	projects = frappe.get_all(
		"GitLab Project", filters={"implementation": ["is", "set"]}, fields=["name", "project_id"]
	)
	for project in projects:
		# one unreachable project (timeout, 404, expired token) must not stop the others
		try:
			releases = get_releases_for_project(project.project_id)
		except Exception:
			frappe.log_error(frappe.get_traceback(), f"GitLab Release Sync Error - {project.name}")
			continue
		for release in releases:
			# a savepoint per release: one broken release must not undo the others of this run
			frappe.db.savepoint("gitlab_release_sync")
			try:
				upsert_release(project.name, release)
			except Exception:
				frappe.db.rollback(save_point="gitlab_release_sync")
				frappe.log_error(frappe.get_traceback(), f"GitLab Release Sync Error - {project.name}")
	frappe.db.commit()
	return "Releases synced successfully"


def upsert_release(gitlab_project, release):
	"""Create or update one GitLab Release from the API payload; returns its name."""
	name = f"{gitlab_project}-{release['tag_name']}"
	doc = (
		frappe.get_doc("GitLab Release", name)
		if frappe.db.exists("GitLab Release", name)
		else frappe.new_doc("GitLab Release")
	)
	if doc.is_new():
		doc.gitlab_project = gitlab_project
		doc.tag_name = release["tag_name"]
	doc.title = release.get("name") or release["tag_name"]
	doc.description = release.get("description") or ""
	doc.released_at = _parse_gitlab_datetime(release.get("released_at"))
	doc.upcoming = 1 if release.get("upcoming_release") else 0
	doc.web_url = (release.get("_links") or {}).get("self") or ""
	doc.last_synced = frappe.utils.now_datetime()
	doc.set("milestones", [])
	for milestone in release.get("milestones") or []:
		milestone_name = frappe.db.get_value(
			"GitLab Milestones", {"milestone_id": int(milestone["id"]), "gitlab_project": gitlab_project}, "name"
		)
		if milestone_name:
			doc.append("milestones", {"gitlab_milestone": milestone_name})
	doc.save(ignore_permissions=True)
	return doc.name
