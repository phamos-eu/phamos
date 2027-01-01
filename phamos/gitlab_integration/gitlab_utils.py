from frappe.auth import get_decrypted_password
import requests
import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, get_datetime, get_system_timezone, getdate, now_datetime
import json
import hashlib
import hmac
import re
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from rq.timeouts import BaseTimeoutException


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


WEBHOOK_RECEIVER_PATH = "/api/method/phamos.gitlab_integration.gitlab_utils.gitlab_webhook_receiver"
# Set for an hour after the missing secret was logged: anyone can call the receiver.
WEBHOOK_SECRET_WARNED_KEY = "gitlab_webhook_secret_warned"
WEBHOOK_TIMEOUT = 30


def get_webhook_secret():
    """The webhook secret of GitLab Settings; None when it is not set or can't be read, for example
    after the site's encryption_key was changed (#2507)."""
    messages = len(frappe.local.message_log)
    try:
        return get_decrypted_password(
            "GitLab Settings", "GitLab Settings", "webhook_secret", raise_exception=False
        ) or None
    except Exception:
        return None
    finally:
        # Frappe's hint about the encryption key must not reach a guest with the answer.
        del frappe.local.message_log[messages:]


def require_webhook_secret():
    secret = get_webhook_secret()
    if not secret:
        frappe.throw(_("Enter the Webhook Secret in GitLab Settings first: it is missing or can't be read."))
    return secret


def webhook_payload(webhook_base_url, secret):
    """What GitLab gets for our webhook, on a new project and on an existing one."""
    return {
        "url": webhook_base_url.rstrip("/") + WEBHOOK_RECEIVER_PATH,
        "token": secret,
        "issues_events": True,
        "note_events": True,
        "merge_requests_events": True,
        "enable_ssl_verification": False,
    }


# Cache so we don't call /api/v4/users/{id} more than once per user per sync run
_user_email_cache = {}

def get_user_email(user_id):
    """
    Try to resolve a GitLab user's email from their user ID.
    GitLab shows the address only to an administrator's token, unless the user made it public.
    Hidden: the ERPNext User whose address starts with the GitLab user name (#2511), else None.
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
            email = data.get("public_email") or data.get("email") or _email_of_erpnext_user(data.get("username"))
            _user_email_cache[user_id] = email
            return email
    except BaseTimeoutException:
        # the job ran out of time (#2451): stop, don't swallow it
        raise
    except Exception:
        pass

    _user_email_cache[user_id] = None
    return None


def _email_of_erpnext_user(username):
    """The email of the one ERPNext User called `username`@…, None when there is none or several."""
    if not username:
        return None
    username = username.lower()
    emails = {
        cstr(email).strip().lower()
        for email in frappe.get_all("User", filters={"email": ["like", f"{username}@%"]}, pluck="email")
    }
    # "_" in a user name is a wildcard for "like"
    emails = {email for email in emails if email.split("@")[0] == username}
    return emails.pop() if len(emails) == 1 else None


def get_all_projects(page=1, per_page=100):
    settings = frappe.get_single("GitLab Settings")
    
    all_projects = []
    current_page = page

    while True:
        url = f"{settings.gitlab_url}/api/v4/projects?page={current_page}&per_page={per_page}&order_by=id&sort=asc"
        
        response = requests.request("GET", url, headers=get_gitlab_headers(), timeout=60)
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
    
    response = requests.request("GET", url, headers=get_gitlab_headers(), timeout=60)

    response.raise_for_status()
    return response.json()

def sync_gitlab_labels():
    frappe.has_permission("GitLab Settings", "write", throw=True)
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

                resp = requests.get(url, headers=headers, timeout=60)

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
    frappe.has_permission("GitLab Settings", "write", throw=True)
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

        response = requests.get(base_url, headers=get_gitlab_headers(), params=params, timeout=60)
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
        response = requests.post(graphql_url, json=payload, headers=headers, timeout=30)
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

    except BaseTimeoutException:
        raise
    except Exception as e:
        frappe.log_error(
            title="GitLab Parent Fetch Error",
            message=f"Project: {project_path}, Issue IID: {issue_iid}, Error: {str(e)}"
        )
        return None


_PARENT_BATCH_SIZE = 100

_PARENTS_QUERY = """
query GetWorkItemParents($projectPath: ID!, $iids: [String!], $first: Int) {
  project(fullPath: $projectPath) {
    workItems(iids: $iids, first: $first) {
      nodes {
        iid
        widgets {
          ... on WorkItemWidgetHierarchy {
            parent {
              iid
              namespace { fullPath }
            }
          }
        }
      }
    }
  }
}
"""


def get_issue_parents(project_path, issue_iids):
    """Parents of many issues of one project, {issue iid: parent iid}, both as strings.

    One GraphQL request per 100 issues instead of one per issue (#2451): a full sync of a large
    project made thousands of calls and ran past its time limit. Only parents in the same project
    are returned, since the sync maps the parent's iid to an issue of this project. Issues without
    a parent are left out. A request that fails is logged, and its issues keep their parent."""
    settings = frappe.get_single("GitLab Settings")
    graphql_url = f"{settings.gitlab_url}/api/graphql"
    headers = {
        "Content-Type": "application/json",
        "PRIVATE-TOKEN": get_decrypted_password("GitLab Settings", "GitLab Settings", "access_token"),
    }
    iids = [str(iid) for iid in issue_iids]
    parents = {}
    for start in range(0, len(iids), _PARENT_BATCH_SIZE):
        batch = iids[start : start + _PARENT_BATCH_SIZE]
        payload = {
            "query": _PARENTS_QUERY,
            "variables": {"projectPath": project_path, "iids": batch, "first": len(batch)},
        }
        try:
            response = requests.post(graphql_url, json=payload, headers=headers, timeout=60)
            response.raise_for_status()
            data = response.json()
            if data.get("errors"):
                frappe.log_error(
                    title="GitLab GraphQL Error",
                    message=f"Project: {project_path}, Issue IIDs: {batch[0]}–{batch[-1]}, Errors: {data['errors']}",
                )
                continue
            nodes = ((((data.get("data") or {}).get("project") or {}).get("workItems") or {}).get("nodes")) or []
            for node in nodes:
                for widget in node.get("widgets") or []:
                    parent = widget.get("parent")
                    if parent and (parent.get("namespace") or {}).get("fullPath") == project_path:
                        parents[str(node["iid"])] = str(parent["iid"])
        except BaseTimeoutException:
            raise
        except Exception:
            frappe.log_error(
                title="GitLab Parent Fetch Error",
                message=f"Project: {project_path}, Issue IIDs: {batch[0]}–{batch[-1]}\n{frappe.get_traceback()}",
            )
    return parents


def get_label_events_for_project_issue(project_id, issue_iid, strict=False):
    """Fetch every label add/remove event GitLab recorded for this issue via its
    Resource Label Events API — lets us find exactly when a label was first
    added straight from GitLab, without depending on our webhook having caught
    it live. With strict=True a failed page raises instead of returning the
    events fetched so far, for callers that treat the result as the full history."""
    return _get_issue_events(project_id, issue_iid, "label", strict)


def get_milestone_events_for_project_issue(project_id, issue_iid):
    """Every time this issue was put into a milestone or taken out of one (#2554). A failed page
    raises: a partial history would look like milestones the issue never left."""
    return _get_issue_events(project_id, issue_iid, "milestone", strict=True)


def _get_issue_events(project_id, issue_iid, kind, strict):
    settings = frappe.get_single("GitLab Settings")
    base_url = settings.gitlab_url.rstrip("/")
    headers = get_gitlab_headers()

    events = []
    page = 1
    while True:
        resp = requests.get(
            f"{base_url}/api/v4/projects/{project_id}/issues/{issue_iid}/resource_{kind}_events",
            headers=headers,
            params={"per_page": 100, "page": page},
            timeout=30,
        )
        if resp.status_code != 200:
            if strict:
                resp.raise_for_status()
                raise frappe.ValidationError(
                    f"GitLab {kind} events returned {resp.status_code} for issue {issue_iid}"
                )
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
_LEDGER_RECENT_WINDOW = timedelta(hours=6)


def _sync_ledgers_safely(issue_doc_name, issue):
    """Regular-sync safety net for the GitLab Issue Label Ledger and the GitLab
    Issue Milestone Ledger. The GitLab calls run as their own background jobs so
    they never stretch this sync past its timeout, and a failure is logged on its
    own so the issue still syncs."""
    from phamos.gitlab_integration.label_ledger import (
        enqueue_issue_label_ledger_sync,
        label_ledger_needs_sync,
    )
    from phamos.gitlab_integration.milestone_ledger import (
        enqueue_issue_milestone_ledger_sync,
        milestone_ledger_needs_sync,
    )

    # GitLab timestamps are UTC, so compare against UTC now
    updated_at = _parse_gitlab_datetime(issue.get("updated_at"))
    recently_updated = bool(
        updated_at and updated_at >= datetime.utcnow() - _LEDGER_RECENT_WINDOW
    )

    try:
        if label_ledger_needs_sync(issue_doc_name, issue.get("labels", []), recently_updated):
            enqueue_issue_label_ledger_sync(issue_doc_name, source="Sync")
    except BaseTimeoutException:
        raise
    except Exception:
        frappe.log_error(frappe.get_traceback(), f"Label Ledger Sync Failed - {issue_doc_name}")

    try:
        milestone_id = (issue.get("milestone") or {}).get("id")
        if milestone_ledger_needs_sync(issue_doc_name, milestone_id, recently_updated):
            enqueue_issue_milestone_ledger_sync(issue_doc_name, source="Sync")
    except BaseTimeoutException:
        raise
    except Exception:
        frappe.log_error(frappe.get_traceback(), f"Milestone Ledger Sync Failed - {issue_doc_name}")


def get_milestones_for_project(project_id):
    settings = frappe.get_single("GitLab Settings")
    base_url = settings.gitlab_url.rstrip("/")

    headers = get_gitlab_headers()
    milestones = []
    page = 1

    while True:
        url = f"{base_url}/api/v4/projects/{project_id}/milestones"
        params = {"per_page": 100, "page": page}
        response = requests.get(url, headers=headers, params=params, timeout=60)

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
    frappe.has_permission("GitLab Settings", "write", throw=True)
    projects = get_all_projects()

    for project in projects:
        namespace = project.get("namespace", {})
        group = None
        if namespace.get("kind") == "group":
            group = frappe.db.get_value("GitLab Group", {"group_id": namespace["id"]}, "name") or None
        values = {
            "title": project["name"],
            "namespace": project.get("path_with_namespace"),
            "web_url": project["web_url"],
            "group": group,
        }

        existing = frappe.db.exists("GitLab Project", {"project_id": project["id"]})
        if existing:
            doc = frappe.get_doc("GitLab Project", existing)
            # an unchanged project is not saved: runs every 2 hours
            if all(cstr(doc.get(key)) == cstr(value) for key, value in values.items()):
                continue
        else:
            doc = frappe.new_doc("GitLab Project")
            doc.project_id = project["id"]

        doc.update(values)
        doc.save(ignore_permissions=True)

    frappe.db.commit()
    return "Projects synced successfully"

# Each run reads back a little further than the last one, so an issue saved in GitLab while the
# previous run was fetching is not missed
_INCREMENTAL_OVERLAP = timedelta(minutes=30)

_ISSUE_SYNC_TIMEOUT = 30 * 60


def _system_to_utc(value):
    """A naive datetime in the system time zone (how Frappe stores it) as naive UTC, the way
    _parse_gitlab_datetime returns GitLab's timestamps."""
    local = get_datetime(value).replace(tzinfo=ZoneInfo(get_system_timezone()))
    return local.astimezone(timezone.utc).replace(tzinfo=None)


def _same_value(fieldtype, old, new):
    """Compare a stored value with the one from GitLab the way the database would store it."""
    if fieldtype == "Date":
        return (getdate(old) if old else None) == (getdate(new) if new else None)
    if fieldtype == "Datetime":
        return (get_datetime(old) if old else None) == (get_datetime(new) if new else None)
    if fieldtype in ("Int", "Check", "Float", "Currency", "Percent", "Duration"):
        return flt(old) == flt(new)
    return cstr(old) == cstr(new)


def _issue_changed(row, fields):
    meta = frappe.get_meta("GitLab Issue")
    for key, value in fields.items():
        df = meta.get_field(key)
        if not _same_value(df.fieldtype if df else "Data", row.get(key), value):
            return True
    return False


def _issue_fields_from_gitlab(issue, project_name, milestone_cache):
    milestone_id = (issue.get("milestone") or {}).get("id")
    milestone_name = None
    if milestone_id:
        if milestone_id not in milestone_cache:
            name = frappe.db.get_value(
                "GitLab Milestones", {"milestone_id": milestone_id, "gitlab_project": project_name}, "name"
            )
            if not name:
                # the milestone sync fills in the rest at night
                milestone_doc = frappe.new_doc("GitLab Milestones")
                milestone_doc.milestone_id = milestone_id
                milestone_doc.gitlab_project = project_name
                milestone_doc.save(ignore_permissions=True)
                name = milestone_doc.name
            milestone_cache[milestone_id] = name
        milestone_name = milestone_cache[milestone_id]

    assignee = issue.get("assignee") or {}
    fields = {
        "title": _normalize_issue_text(issue.get("title", "")),
        "description": _normalize_issue_text(issue.get("description", "")),
        "state": issue["state"],
        "due_date": issue.get("due_date") or None,
        "assignee": assignee.get("name", ""),
        "assignee_email": (get_user_email(assignee["id"]) if assignee.get("id") else "") or "",
        "gitlab_username": assignee.get("username", ""),
        "issue_url": issue["web_url"],
        "labels": ", ".join(issue.get("labels", [])),
        "confidential": 1 if issue.get("confidential") else 0,
    }
    fields.update(_get_issue_timestamp_fields(issue))
    fields.update(_get_issue_time_fields(issue))
    if milestone_name:
        fields["gitlab_milestone"] = milestone_name
    return fields


def _sync_project_issues(project, full=False):
    """Sync the issues of one GitLab Project and commit.

    Incremental (full=False, the 2-hourly run): only issues GitLab changed since the last sync.
    Full (the nightly run and the sync buttons): every issue, which also finds issues deleted in
    GitLab and parents that changed. Either way only issues that changed are saved, and the
    label history and parent are fetched only for issues that changed, so a run makes a few calls
    per changed issue instead of a few per issue."""
    started_at = now_datetime()
    since = _system_to_utc(project.last_synced) - _INCREMENTAL_OVERLAP if project.last_synced else None
    updated_after = since.strftime("%Y-%m-%dT%H:%M:%SZ") if since and not full else None

    issues = get_issues_for_project(project.project_id, updated_after=updated_after)
    trigger_label = frappe.db.get_single_value("GitLab Settings", "cycle_time_trigger_label")
    compared = ["name", "issue_id", "parent_issue", "cycle_start_label_set_at", *_ISSUE_COMPARED_FIELDS]
    stored = {
        row.issue_id: row
        for row in frappe.get_all("GitLab Issue", filters={"gitlab_project": project.name}, fields=compared)
    }
    issue_names = {iid: row.name for iid, row in stored.items()}
    changed_iids = set()
    milestone_cache = {}

    for issue in issues:
        iid = str(issue["iid"])
        try:
            fields = _issue_fields_from_gitlab(issue, project.name, milestone_cache)
            row = stored.get(iid)
            if not row:
                doc = frappe.new_doc("GitLab Issue")
                doc.update(fields)
                doc.update({"issue_id": iid, "gitlab_project": project.name})
                doc.save(ignore_permissions=True)
                issue_names[iid] = doc.name
            elif _issue_changed(row, fields):
                doc = frappe.get_doc("GitLab Issue", row.name)
                doc.update(fields)
                doc.save(ignore_permissions=True)

            updated_at = _parse_gitlab_datetime(issue.get("updated_at"))
            if not row or not since or not updated_at or updated_at >= since:
                changed_iids.add(iid)

            if trigger_label and iid in changed_iids and not (row and row.cycle_start_label_set_at):
                # Don't gate on the label still being in the issue's current labels: it's often been
                # replaced by a later-stage label (e.g. "Ready for Production") by the time we
                # re-sync, but GitLab's label event history still has the original add.
                sync_cycle_start_label_from_gitlab(issue_names[iid])

            _sync_ledgers_safely(issue_names[iid], issue)

        except BaseTimeoutException:
            # The job ran out of time: stop here instead of logging it as an error of this issue
            # and running on into the next one (#2451). The job fails and Frappe logs it once.
            raise
        except Exception:
            frappe.log_error(
                title="GitLab Issue Sync Error",
                message=f"Project: {project.title}, Issue IID: {iid}\n{frappe.get_traceback()}",
            )

    # Parent linking: only for issues that changed, and for every issue in a full sync (a new
    # parent doesn't always change the child's updated_at). Fetched 100 issues per GraphQL request.
    if project.namespace:
        lookup = [
            str(issue["iid"])
            for issue in issues
            if str(issue["iid"]) in issue_names and (full or str(issue["iid"]) in changed_iids)
        ]
        parents = get_issue_parents(project.namespace, lookup) if lookup else {}
        for iid, parent_iid in parents.items():
            try:
                parent_name = issue_names.get(parent_iid)
                current = stored[iid].parent_issue if iid in stored else None
                if parent_name and parent_name != current:
                    frappe.db.set_value("GitLab Issue", issue_names[iid], "parent_issue", parent_name)
            except BaseTimeoutException:
                raise
            except Exception:
                frappe.log_error(
                    title="GitLab Parent Link Error",
                    message=f"Project: {project.title}, Issue IID: {iid}\n{frappe.get_traceback()}",
                )

    if full:
        mark_issues_deleted_in_gitlab(project.name, {str(issue["iid"]) for issue in issues})

    # set_value without touching modified: the projects keep their order and nothing else changes
    frappe.db.set_value("GitLab Project", project.name, "last_synced", started_at, update_modified=False)
    frappe.db.commit()
    return len(issues)


_ISSUE_COMPARED_FIELDS = [
    "title", "description", "state", "due_date", "assignee", "assignee_email", "gitlab_username",
    "issue_url", "labels", "created_at", "closed_at", "aging_days", "time_estimate_hours",
    "time_spent_hours", "gitlab_milestone", "confidential",
]
_PROJECT_SYNC_FIELDS = ["name", "project_id", "title", "namespace", "last_synced"]


def sync_all_issues(full=True):
    """Issues of every GitLab Project, one project after the other. The 2-hourly run passes
    full=False. Not whitelisted on purpose: it takes longer than a page request may (#2585), the
    "Sync All Issues" button starts sync_all_issues_background."""
    frappe.has_permission("GitLab Settings", "write", throw=True)
    full = cint(full)
    for project in frappe.get_all("GitLab Project", fields=_PROJECT_SYNC_FIELDS):
        try:
            _sync_project_issues(project, full=full)
        except BaseTimeoutException:
            raise
        except Exception:
            frappe.db.rollback()
            frappe.log_error(
                title="GitLab Project Sync Error",
                message=f"Project: {project.title}\n{frappe.get_traceback()}",
            )
    return "Issues synced successfully"


def sync_project_issues_job(project_name, full=True):
    """One project's issues as a job of its own, queued by _queue_issue_syncs."""
    project = frappe.db.get_value("GitLab Project", project_name, _PROJECT_SYNC_FIELDS, as_dict=True)
    if not project:
        return
    try:
        _sync_project_issues(project, full=full)
    except BaseTimeoutException:
        raise
    except Exception:
        frappe.db.rollback()
        frappe.log_error(
            title="GitLab Project Sync Error",
            message=f"Project: {project.title}\n{frappe.get_traceback()}",
        )


def _queue_issue_syncs():
    """The full sync of every project's issues, each as a job of its own (#2451). Returns the
    number of projects. A project whose job is still waiting or running is not queued again."""
    projects = frappe.get_all("GitLab Project", pluck="name")
    for project_name in projects:
        frappe.enqueue(
            "phamos.gitlab_integration.gitlab_utils.sync_project_issues_job",
            queue="long",
            timeout=_ISSUE_SYNC_TIMEOUT,
            job_id=f"gitlab_issue_sync_{project_name}",
            deduplicate=True,
            project_name=project_name,
            full=True,
        )
    return len(projects)


@frappe.whitelist()
def sync_all_issues_background():
    """The "Sync All Issues" button in GitLab Settings."""
    frappe.has_permission("GitLab Settings", "write", throw=True)
    return {
        "status": "queued",
        "message": _("The issues of {0} projects are synced in the background.").format(_queue_issue_syncs()),
    }


def _queue_sync(method, job_id):
    frappe.enqueue(
        f"phamos.gitlab_integration.gitlab_utils.{method}",
        queue="long",
        timeout=_ISSUE_SYNC_TIMEOUT,
        job_id=job_id,
        deduplicate=True,
    )


@frappe.whitelist()
def sync_gitlab_milestones_background():
    """ "Sync Milestones" in the menu "GitLab Sync"."""
    frappe.has_permission("GitLab Settings", "write", throw=True)
    _queue_sync("sync_gitlab_milestones", "gitlab_milestone_sync")
    return {"status": "queued", "message": _("The milestones are synced in the background.")}


@frappe.whitelist()
def sync_gitlab_labels_background():
    """ "Sync Labels" in the menu "GitLab Sync"."""
    frappe.has_permission("GitLab Settings", "write", throw=True)
    _queue_sync("sync_gitlab_labels", "gitlab_label_sync")
    return {"status": "queued", "message": _("The labels are synced in the background.")}


@frappe.whitelist()
def sync_issues_for_project(project_name):
    # the button on GitLab Project: who may change this project (#2512)
    frappe.has_permission("GitLab Project", "write", doc=project_name, throw=True)
    project = frappe.db.get_value("GitLab Project", project_name, _PROJECT_SYNC_FIELDS, as_dict=True)
    if not project:
        frappe.throw("Project not found")

    try:
        _sync_project_issues(project, full=True)
    except Exception:
        frappe.db.rollback()
        frappe.log_error(frappe.get_traceback(), f"GitLab Project Sync Error - {project.title}")
        frappe.throw("Failed to sync issues")

    return f"Issues synced successfully for {project.title}"


def sync_gitlab_milestones():
    frappe.has_permission("GitLab Settings", "write", throw=True)
    projects = frappe.get_all("GitLab Project", fields=["name", "project_id"])

    for project in projects:
        existing_project = project["name"]
        milestones = get_milestones_for_project(project["project_id"])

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

            except BaseTimeoutException:
                raise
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
    """Every GitLab project gets one webhook to this site, with the secret of GitLab Settings. Run it
    again after changing the secret: existing webhooks get the new one (#2507)."""
    frappe.has_permission("GitLab Settings", "write", throw=True)
    settings = frappe.get_single("GitLab Settings")

    if not settings.gitlab_url:
        frappe.throw(_("GitLab URL not set"))
    if not settings.webhook_base_url:
        frappe.throw(_("Webhook Base URL not set"))

    payload = webhook_payload(settings.webhook_base_url, require_webhook_secret())
    headers = get_gitlab_headers()
    results = []

    for project in frappe.get_all("GitLab Project", fields=["name", "project_id", "title"]):
        hooks_url = f"{settings.gitlab_url.rstrip('/')}/api/v4/projects/{project['project_id']}/hooks"
        try:
            ok, result = _set_project_webhook(hooks_url, payload, headers)
        except Exception as ex:
            ok, result = False, f"error: {ex}"
        results.append(f"{'✅' if ok else '❌'} {project['title']} — {result}")

    return "\n".join(results)


def _set_project_webhook(hooks_url, payload, headers):
    """Create or update the project's webhook to this site. Returns (worked, what happened)."""
    response = requests.get(hooks_url, headers=headers, params={"per_page": 100}, timeout=WEBHOOK_TIMEOUT)
    if response.status_code != 200:
        return False, f"webhooks could not be read: {response.text}"

    # The address was registered with a double slash before, while the base URL ended with one.
    ours = [hook for hook in response.json() if _same_webhook_url(hook.get("url"), payload["url"])]
    if not ours:
        response = requests.post(hooks_url, json=payload, headers=headers, timeout=WEBHOOK_TIMEOUT)
        if response.status_code == 201:
            return True, "webhook registered"
        return False, f"failed: {response.text}"

    ours.sort(key=lambda hook: hook["url"] != payload["url"])
    kept, *duplicates = ours
    # GitLab never tells which secret a webhook has, so it is always sent. The TLS check stays as it is
    # on the webhook: someone may have switched it on.
    update = {key: value for key, value in payload.items() if key != "enable_ssl_verification"}
    response = requests.put(f"{hooks_url}/{kept['id']}", json=update, headers=headers, timeout=WEBHOOK_TIMEOUT)
    if response.status_code != 200:
        return False, f"failed to update the webhook: {response.text}"
    result = "webhook updated"

    if kept.get("alert_status") not in (None, "executable"):
        # GitLab switches a webhook off after some refused events, and on again after a test that
        # works. The receiver answers a push event without doing anything.
        test = requests.post(
            f"{hooks_url}/{kept['id']}/test/push_events", headers=headers, timeout=WEBHOOK_TIMEOUT
        )
        result += ", test sent to switch it on again" if test.status_code == 201 else (
            ", but GitLab has switched it off: send a test event in GitLab"
        )

    for hook in duplicates:
        response = requests.delete(f"{hooks_url}/{hook['id']}", headers=headers, timeout=WEBHOOK_TIMEOUT)
        result += ", duplicate removed" if response.status_code == 204 else ", duplicate could not be removed"
    return True, result


def _same_webhook_url(url, expected):
    def normal(value):
        scheme, _sep, rest = cstr(value).partition("://")
        return scheme, re.sub(r"/{2,}", "/", rest)

    return normal(url) == normal(expected)


def _warn_sync_failed():
    # a warning on the Phriend of the warning role (#2012); the job still fails as before
    from phamos.phriend import events as phriend_events

    phriend_events.gitlab_sync_failed()


@frappe.whitelist()
def sync_gitlab_data():
    """
    Full sync: projects and milestones here, then each project's issues, the releases and the
    merge requests as jobs of their own, so no job runs long enough to hit its time limit or to
    hold up a deploy. Runs every night and after a deploy.
    """
    # before the try: a refused user is no failed sync, so nobody gets a warning
    frappe.has_permission("GitLab Settings", "write", throw=True)
    try:
        sync_projects_only()
        sync_gitlab_milestones()
        _queue_issue_syncs()
        frappe.enqueue(
            "phamos.gitlab_integration.gitlab_utils.sync_gitlab_releases",
            queue="long",
            timeout=_ISSUE_SYNC_TIMEOUT,
            job_id="gitlab_release_sync",
            deduplicate=True,
        )
        # merge requests for the Team Cockpit (#1977), in a job of their own
        from phamos.gitlab_integration.merge_requests import sync_all_merge_requests_background

        sync_all_merge_requests_background()
    except Exception:
        _warn_sync_failed()
        raise
    return "Sync complete"


def sync_gitlab_data_incremental():
    """Every 2 hours: projects, and the issues GitLab changed since the last sync."""
    try:
        sync_projects_only()
        sync_all_issues(full=False)
    except Exception:
        _warn_sync_failed()
        raise
    return "Sync complete"


@frappe.whitelist()
def sync_gitlab_data_background():
    """The nightly full sync, and the sync button."""
    frappe.has_permission("GitLab Settings", "write", throw=True)
    frappe.enqueue(
        method="phamos.gitlab_integration.gitlab_utils.sync_gitlab_data",
        queue="long",
        timeout=_ISSUE_SYNC_TIMEOUT,
        job_id="gitlab_full_sync",
        deduplicate=True,
    )
    return {
        "status": "queued",
        "message": "GitLab sync queued as background job",
    }


def sync_gitlab_data_incremental_background():
    frappe.enqueue(
        method="phamos.gitlab_integration.gitlab_utils.sync_gitlab_data_incremental",
        queue="long",
        timeout=_ISSUE_SYNC_TIMEOUT,
        job_id="gitlab_incremental_sync",
        deduplicate=True,
    )


def _webhook_token_is_valid():
    """The request has our secret. Without a readable secret nobody gets in (#2507)."""
    expected = get_webhook_secret()
    if not expected:
        if not frappe.cache.get_value(WEBHOOK_SECRET_WARNED_KEY, expires=True):
            frappe.cache.set_value(WEBHOOK_SECRET_WARNED_KEY, 1, expires_in_sec=3600)
            frappe.log_error(
                title="GitLab Webhook: secret missing or unreadable",
                message=(
                    "Events from GitLab are refused. Enter the Webhook Secret in GitLab Settings and save, "
                    "then click Set Webhooks there. After a change of the site's encryption_key the stored "
                    "secret can't be read any more."
                ),
            )
        return False
    # as bytes: compare_digest takes no str with other than ASCII characters
    token = cstr(frappe.request.headers.get("X-Gitlab-Token"))
    return hmac.compare_digest(token.encode(), expected.encode())


@frappe.whitelist(allow_guest=True)
def gitlab_webhook_receiver():
    if not _webhook_token_is_valid():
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
        "confidential": 1 if issue_attrs.get("confidential") else 0,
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

    changes = payload.get("changes") or {}
    # No labels_list guard — removing the last label must still close its ledger row
    labels_changed = action == "open" or "labels" in changes
    milestone_changed = action == "open" or "milestone_id" in changes
    if labels_changed or milestone_changed:
        from phamos.gitlab_integration.label_ledger import enqueue_issue_label_ledger_sync
        from phamos.gitlab_integration.milestone_ledger import enqueue_issue_milestone_ledger_sync

        issue_doc_name = frappe.db.get_value(
            "GitLab Issue",
            {"issue_id": issue_iid, "gitlab_project": project_doc_name},
            "name"
        )
        if issue_doc_name and labels_changed:
            enqueue_issue_label_ledger_sync(issue_doc_name)
        if issue_doc_name and milestone_changed:
            enqueue_issue_milestone_ledger_sync(issue_doc_name)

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
    frappe.has_permission("GitLab Settings", "write", throw=True)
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
    frappe.has_permission("GitLab Settings", "write", throw=True)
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
    frappe.has_permission("GitLab Settings", "write", throw=True)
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
    frappe.has_permission("GitLab Settings", "write", throw=True)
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
    frappe.has_permission("GitLab Settings", "write", throw=True)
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
		except BaseTimeoutException:
			raise
		except Exception:
			frappe.log_error(frappe.get_traceback(), f"GitLab Release Sync Error - {project.name}")
			continue
		for release in releases:
			# a savepoint per release: one broken release must not undo the others of this run
			frappe.db.savepoint("gitlab_release_sync")
			try:
				upsert_release(project.name, release)
			except BaseTimeoutException:
				raise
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
