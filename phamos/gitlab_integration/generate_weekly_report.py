# Copyright (c) 2025, phamos.eu and contributors
# For license information, please see license.txt

import json
from datetime import datetime

import frappe
import requests
from frappe.auth import get_decrypted_password
from frappe.utils import add_to_date, now_datetime, nowdate

from phamos.phamos.doctype.working_mode.working_mode import LEGACY_ACTIVITY_TYPES

from .gitlab_utils import get_gitlab_headers

PROD_LABELS = ["Merged into Production", "Testing on Production"]
PROD_LABEL_FIELDS = {
    "Merged into Production": "merged_to_production_at",
    "Testing on Production": "testing_on_production_at",
}

# Hours without a Working Mode (#2408): rows older than Working Mode that the migration of #2410
# did not map, or rows with another Activity Type.
UNSPECIFIED_MODE = "Not specified"


def _get_week_range(from_date=None, to_date=None):
    if from_date and to_date:
        return str(from_date), str(to_date)
    # Default: previous 7 days (yesterday back to 7 days ago)
    yesterday = add_to_date(nowdate(), days=-1)
    week_ago = add_to_date(nowdate(), days=-7)
    return str(week_ago), str(yesterday)


def sync_production_label_timestamps(implementation_name):
    """
    For all GitLab projects linked to this implementation, fetch label events
    from the GitLab API to populate merged_to_production_at / testing_on_production_at
    on any GitLab Issue that currently has those labels but lacks the timestamp.
    """
    settings = frappe.get_single("GitLab Settings")
    headers = get_gitlab_headers()
    base_url = settings.gitlab_url.rstrip("/")

    projects = frappe.get_all(
        "GitLab Project",
        filters={"implementation": implementation_name},
        fields=["name", "project_id"],
    )

    for project in projects:
        for label_name, field_name in PROD_LABEL_FIELDS.items():
            page = 1
            while True:
                resp = requests.get(
                    f"{base_url}/api/v4/projects/{project.project_id}/issues",
                    headers=headers,
                    params={"labels": label_name, "state": "all", "per_page": 100, "page": page},
                    timeout=30,
                )
                if resp.status_code != 200:
                    break
                issues = resp.json()
                if not issues:
                    break

                for issue in issues:
                    issue_iid = str(issue["iid"])
                    doc_name = frappe.db.get_value(
                        "GitLab Issue",
                        {"issue_id": issue_iid, "gitlab_project": project.name},
                        "name",
                    )
                    if not doc_name:
                        continue

                    existing_ts = frappe.db.get_value("GitLab Issue", doc_name, field_name)
                    if existing_ts:
                        continue

                    # Fetch label events to find the add timestamp
                    events_resp = requests.get(
                        f"{base_url}/api/v4/projects/{project.project_id}/issues/{issue_iid}/resource_label_events",
                        headers=headers,
                        timeout=30,
                    )
                    if events_resp.status_code != 200:
                        continue

                    added_at = None
                    for event in events_resp.json():
                        if (
                            event.get("action") == "add"
                            and event.get("label", {}).get("name") == label_name
                        ):
                            added_at = event.get("created_at")
                            break

                    if added_at:
                        # GitLab returns ISO 8601 with Z; convert to naive datetime for Frappe
                        try:
                            dt = datetime.strptime(added_at, "%Y-%m-%dT%H:%M:%S.%fZ")
                        except ValueError:
                            dt = datetime.strptime(added_at, "%Y-%m-%dT%H:%M:%SZ")
                        frappe.db.set_value("GitLab Issue", doc_name, field_name, dt)

                page += 1

    frappe.db.commit()


def get_deployed_issues(implementation_name, from_date, to_date):
    """
    Return reportable parent GitLab Issues for deployment activity in the date range.

    A deployed child is retained as context on its parent, but is never returned as a
    top-level report item.
    """
    project_names = frappe.get_all(
        "GitLab Project",
        filters={"implementation": implementation_name},
        pluck="name",
    )
    if not project_names:
        return []

    from_dt = f"{from_date} 00:00:00"
    to_dt = f"{to_date} 23:59:59"

    issues = frappe.db.sql(
        """
        SELECT
            name, issue_id, title, description, state,
            labels, issue_url, assignee, parent_issue,
            merged_to_production_at, testing_on_production_at
        FROM `tabGitLab Issue`
        WHERE gitlab_project IN %(projects)s
          AND (
              (merged_to_production_at BETWEEN %(from_dt)s AND %(to_dt)s)
              OR (testing_on_production_at BETWEEN %(from_dt)s AND %(to_dt)s)
          )
        ORDER BY COALESCE(merged_to_production_at, testing_on_production_at)
        """,
        {"projects": project_names, "from_dt": from_dt, "to_dt": to_dt},
        as_dict=True,
    )
    if not issues:
        return issues

    parent_names = {issue.parent_issue for issue in issues if issue.parent_issue}
    parents = (
        frappe.get_all(
            "GitLab Issue",
            filters={"name": ["in", list(parent_names)]},
            fields=[
                "name",
                "issue_id",
                "title",
                "description",
                "state",
                "labels",
                "issue_url",
                "assignee",
                "parent_issue",
                "merged_to_production_at",
                "testing_on_production_at",
            ],
        )
        if parent_names
        else []
    )
    report_issues = _group_deployed_issues_by_parent(issues, parents)

    context_issue_names = {
        source["name"]
        for report_issue in report_issues
        for source in report_issue["deployment_sources"]
    }
    context_issue_names.update(report_issue["name"] for report_issue in report_issues)
    comments = frappe.get_all(
        "GitLab Issue Comment",
        filters={"parent": ["in", list(context_issue_names)]},
        fields=["parent", "author", "comment", "commented_at"],
        order_by="commented_at asc",
    )
    comments_by_issue = {}
    for c in comments:
        comments_by_issue.setdefault(c.parent, []).append(c)

    for report_issue in report_issues:
        report_issue["comments"] = comments_by_issue.get(report_issue["name"], [])
        for source in report_issue["deployment_sources"]:
            source["comments"] = comments_by_issue.get(source["name"], [])

    return report_issues


def _group_deployed_issues_by_parent(deployed_issues, parent_issues):
    parents_by_name = {issue["name"]: issue for issue in parent_issues}
    report_issues_by_name = {}

    for deployed_issue in deployed_issues:
        report_issue_name = deployed_issue.get("parent_issue") or deployed_issue["name"]
        report_issue = report_issues_by_name.get(report_issue_name)
        if not report_issue:
            report_issue = parents_by_name.get(report_issue_name, deployed_issue).copy()
            report_issue["deployment_sources"] = []
            report_issues_by_name[report_issue_name] = report_issue

        report_issue["deployment_sources"].append(deployed_issue.copy())

    return list(report_issues_by_name.values())


def get_timesheet_breakdown(implementation_name, from_date, to_date):
    """
    Return the hours of the period, in total and per Working Mode (#2408):
    {"total": 12.5, "by_mode": [("Working Alone", 8.0), ("Working with Customer", 4.5)]}

    The mode is the Timesheet row's own (custom_working_mode). Older rows carry it in Activity
    Type ("Working alone", ...); they are read through LEGACY_ACTIVITY_TYPES. The rest is
    UNSPECIFIED_MODE. Modes follow their sort order; modes without hours are left out.
    """
    result = {"total": 0.0, "by_mode": []}
    project_names = frappe.get_all(
        "Project",
        filters={"custom_implementation": implementation_name},
        pluck="name",
    )
    if not project_names:
        return result

    rows = frappe.db.sql(
        """
        SELECT tsd.custom_working_mode AS working_mode, tsd.activity_type, SUM(tsd.hours) AS hours
        FROM `tabTimesheet Detail` tsd
        JOIN `tabTimesheet` ts ON ts.name = tsd.parent
        WHERE ts.docstatus IN (0, 1)
          AND tsd.project IN %(projects)s
          AND DATE(tsd.from_time) BETWEEN %(from_date)s AND %(to_date)s
        GROUP BY tsd.custom_working_mode, tsd.activity_type
        """,
        {"projects": project_names, "from_date": from_date, "to_date": to_date},
        as_dict=True,
    )

    hours_by_mode = {}
    for row in rows:
        hours = float(row.hours or 0)
        result["total"] += hours
        mode = (
            row.working_mode
            or LEGACY_ACTIVITY_TYPES.get((row.activity_type or "").strip().lower())
            or UNSPECIFIED_MODE
        )
        hours_by_mode[mode] = hours_by_mode.get(mode, 0.0) + hours

    order = frappe.get_all("Working Mode", order_by="sort_order asc, name asc", pluck="name")
    rank = {name: index for index, name in enumerate(order)}
    result["by_mode"] = sorted(
        hours_by_mode.items(), key=lambda item: (item[0] == UNSPECIFIED_MODE, rank.get(item[0], len(rank)), item[0])
    )
    return result


def format_timesheet_breakdown(timesheet):
    """The time summary for the report prompt: the total, then one line per Working Mode."""
    lines = [f"Total hours this week: {timesheet['total']:.1f}h"]
    lines += [f"  - {mode}: {hours:.1f}h" for mode, hours in timesheet["by_mode"]]
    return "\n".join(lines)


def _format_issues_for_prompt(issues):
    if not issues:
        return "No tickets found for this period."
    lines = []
    for issue in issues:
        desc = (issue.get("description") or "").strip()
        if len(desc) > 400:
            desc = desc[:397] + "..."

        comments_text = _format_comments(issue.get("comments"))
        deployment_sources = []
        for source in issue.get("deployment_sources") or []:
            if source.get("merged_to_production_at"):
                label_note = "Merged to Production"
                deploy_ts = str(source["merged_to_production_at"])
            else:
                label_note = "Testing on Production"
                deploy_ts = str(source.get("testing_on_production_at") or "")

            relationship = (
                "parent issue"
                if source["name"] == issue["name"]
                else "child issue; context only, never report separately"
            )
            source_desc = (source.get("description") or "").strip()
            if len(source_desc) > 400:
                source_desc = source_desc[:397] + "..."
            deployment_sources.append(
                f"    - #{source['issue_id']}: {source['title']} ({relationship})\n"
                f"      Status: {label_note}\n"
                f"      Deployed at: {deploy_ts}\n"
                f"      Description: {source_desc or '(no description)'}\n"
                f"      Comments:\n{_format_comments(source.get('comments'), indent='        ')}"
            )

        deployment_text = "\n".join(deployment_sources)
        lines.append(
            f"- REPORTABLE PARENT ISSUE #{issue['issue_id']}: {issue['title']}\n"
            f"  URL: {issue.get('issue_url', '')}\n"
            f"  Description: {desc or '(no description)'}\n"
            f"  Parent comments:\n{comments_text}\n"
            f"  Deployment evidence and child context:\n"
            f"{deployment_text}"
        )
    return "\n".join(lines)


def _format_comments(comments, indent="    "):
    if not comments:
        return f"{indent}(no comments)"

    comment_lines = []
    for comment in comments:
        body = (comment.get("comment") or "").strip()
        if len(body) > 300:
            body = body[:297] + "..."
        comment_lines.append(
            f"{indent}- [{comment.get('commented_at', '')}] "
            f"{comment.get('author', 'unknown')}: {body}"
        )
    return "\n".join(comment_lines)


def _call_mistral(system_prompt, user_message):
    try:
        settings = frappe.get_single("phamos Settings")
        api_key = settings.get_password("mistral_api_key") if settings.get("mistral_api_key") else None
        if not api_key:
            frappe.throw("Mistral API key not configured in phamos Settings.")
        model = getattr(settings, "weekly_report_mistral_model", None) or "mistral-small-latest"
        base_url = (getattr(settings, "mistral_base_url", None) or "").strip() or "https://api.mistral.ai/v1"
    except Exception:
        frappe.throw("Could not load Mistral settings from phamos Settings.")

    resp = requests.post(
        f"{base_url}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            "temperature": 0.4,
        },
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def _get_report_settings(implementation_name):
    """Return (prompt, language) from the most specific enabled settings doc."""
    specific = frappe.db.get_value(
        "Customer Weekly Report Settings",
        {"implementation": implementation_name, "enabled": 1},
        ["prompt", "language"],
        as_dict=True,
    )
    if specific and specific.prompt:
        return specific.prompt, specific.language or "German"

    default = frappe.db.get_value(
        "Customer Weekly Report Settings",
        {"is_default": 1, "enabled": 1},
        ["prompt", "language"],
        as_dict=True,
    )
    if default and default.prompt:
        return default.prompt, default.language or "German"

    return None, "German"


def _get_stakeholder_emails(implementation_name):
    rows = frappe.db.get_all(
        "Implementation Stakeholder",
        filters={"parent": implementation_name, "receive_weekly_customer_report": 1},
        fields=["email"],
    )
    return [r.email for r in rows if r.email]


@frappe.whitelist()
def generate_and_send_weekly_report(implementation_name, from_date=None, to_date=None):
    """
    Orchestrates the weekly customer report:
      1. Syncs prod label timestamps from GitLab
      2. Fetches deployed issues for the week
      3. Fetches timesheet breakdown
      4. Calls Mistral to generate the report body
      5. Sends the email to stakeholders marked receive_weekly_customer_report
    """
    # an e-mail to the customer: who may change this Implementation, and with it the recipients (#2512)
    frappe.has_permission("Implementation", "write", doc=implementation_name, throw=True)
    from_date, to_date = _get_week_range(from_date, to_date)

    prompt, language = _get_report_settings(implementation_name)
    if not prompt:
        frappe.throw(
            "No Customer Weekly Report Settings found. "
            "Please create one (default or implementation-specific)."
        )

    recipients = _get_stakeholder_emails(implementation_name)
    if not recipients:
        frappe.throw(
            "No stakeholders with 'Weekly Report' enabled found for this implementation."
        )

    # Step 1: sync timestamps so query is fresh
    try:
        sync_production_label_timestamps(implementation_name)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "Weekly Report: label timestamp sync failed")

    # Step 2: collect data
    issues = get_deployed_issues(implementation_name, from_date, to_date)
    timesheet = get_timesheet_breakdown(implementation_name, from_date, to_date)

    implementation = frappe.get_doc("Implementation", implementation_name)
    customer_name = frappe.db.get_value("Customer", implementation.customer, "customer_name") if implementation.customer else implementation_name

    issues_text = _format_issues_for_prompt(issues)
    timesheet_text = format_timesheet_breakdown(timesheet)

    system_prompt = (
        "You are a professional report writer for a software consultancy called phamos. "
        "Write concise, professional weekly progress reports for customers. "
        "Use clear, non-technical language. Format the report with a brief intro, "
        "a section per deployed ticket (1-2 sentences each), and a time summary at the end. "
        "Only create ticket sections for entries marked REPORTABLE PARENT ISSUE. "
        "Child issues are context for explaining their parent and must never be named, linked, "
        "or reported as separate tickets. "
        f"You MUST write the entire report in {language}. Do not switch languages."
    )

    user_message = (
        f"Customer: {customer_name}\n"
        f"Report period: {from_date} to {to_date}\n\n"
        f"Instructions: {prompt}\n\n"
        "Deployed parent tickets (use child details only as supporting context and use "
        f"'Deployed at' timestamps verbatim — do not invent dates):\n{issues_text}\n\n"
        f"Time tracking (source: Frappe timesheets linked to this implementation):\n{timesheet_text}"
    )

    # Step 3: generate report
    report_body = _call_mistral(system_prompt, user_message)

    # Step 4: send email — subject and footer follow the report language
    _SUBJECT = {
        "German": f"Wochenbericht {from_date} – {to_date} | {customer_name}",
        "English": f"Weekly Report {from_date} – {to_date} | {customer_name}",
        "French": f"Rapport hebdomadaire {from_date} – {to_date} | {customer_name}",
        "Spanish": f"Informe semanal {from_date} – {to_date} | {customer_name}",
        "Italian": f"Report settimanale {from_date} – {to_date} | {customer_name}",
        "Dutch": f"Weekrapport {from_date} – {to_date} | {customer_name}",
    }
    _GREETING = {
        "German": "phamos wünscht einen wunderschönen guten Morgen!",
        "English": "phamos wishes you a wonderful good morning!",
        "French": "phamos vous souhaite une merveilleuse bonne journée !",
        "Spanish": "¡phamos les desea una maravillosa buena mañana!",
        "Italian": "phamos vi augura uno splendido buongiorno!",
        "Dutch": "phamos wenst u een prachtige goedemorgen!",
    }
    _FOOTER = {
        "German": "Bei Fragen wenden Sie sich bitte an Ihren Projektleiter. Vielen Dank.<br><br>Wir wünschen eine gute Woche!<br><b>Ihr team phamos</b>",
        "English": "For any questions, please contact your project manager. Thank you.<br><br>Have a great week!<br><b>Your phamos team</b>",
        "French": "Pour toute question, veuillez contacter votre chef de projet. Merci.<br><br>Bonne semaine !<br><b>Votre équipe phamos</b>",
        "Spanish": "Para cualquier consulta, contacte con su gestor de proyecto. Gracias.<br><br>¡Que tenga una buena semana!<br><b>Su equipo phamos</b>",
        "Italian": "Per qualsiasi domanda, contattare il proprio project manager. Grazie.<br><br>Buona settimana!<br><b>Il vostro team phamos</b>",
        "Dutch": "Voor vragen kunt u contact opnemen met uw projectmanager. Dank u wel.<br><br>Fijne week!<br><b>Uw phamos team</b>",
    }
    subject = _SUBJECT.get(language, _SUBJECT["German"])
    greeting = _GREETING.get(language, _GREETING["German"])
    footer = _FOOTER.get(language, _FOOTER["German"])

    email_body = (
        f"<b><i>{greeting}</i></b><br><br>"
        f"{report_body.replace(chr(10), '<br>')}"
        f"<br><br>{footer}"
    )

    frappe.sendmail(
        recipients=recipients,
        subject=subject,
        message=email_body,
        now=True,
    )

    return {
        "status": "sent",
        "recipients": recipients,
        "issues_count": len(issues),
        "from_date": from_date,
        "to_date": to_date,
    }


@frappe.whitelist()
def send_weekly_reports_for_all_implementations(from_date=None, to_date=None):
    """
    Scheduled entrypoint — see hooks.py "cron" (Monday mornings). Runs inside a worker
    process already, so it's safe to call directly here. For UI-triggered manual testing,
    use send_weekly_reports_for_all_implementations_background instead, which queues this
    so the request doesn't block on however many implementations there are.

    Generates & sends the weekly customer report for every Implementation that has at
    least one stakeholder opted in via 'Weekly Report'. Each implementation is isolated
    so one failure (missing prompt settings, GitLab API error, etc.) doesn't block the rest.
    """
    # e-mails to all customers: the scheduler (Administrator), or who may change GitLab Settings (#2512)
    frappe.has_permission("GitLab Settings", "write", throw=True)
    implementation_names = frappe.db.sql_list(
        """
        SELECT DISTINCT parent
        FROM `tabImplementation Stakeholder`
        WHERE receive_weekly_customer_report = 1
        """
    )

    results = {"sent": [], "failed": []}
    for implementation_name in implementation_names:
        try:
            generate_and_send_weekly_report(implementation_name, from_date, to_date)
            results["sent"].append(implementation_name)
        except Exception:
            frappe.log_error(
                frappe.get_traceback(), f"Weekly Report Failed - {implementation_name}"
            )
            results["failed"].append(implementation_name)

    return results


def _send_weekly_reports_and_notify(from_date, to_date, notify_user):
    """Runs the bulk send, then pushes a realtime summary to whoever triggered it —
    the background job's return value otherwise isn't visible anywhere in the UI."""
    results = send_weekly_reports_for_all_implementations(from_date, to_date)

    sent = results.get("sent") or []
    failed = results.get("failed") or []
    if failed:
        message = f"⚠️ Weekly reports: sent {len(sent)}, failed {len(failed)} ({', '.join(failed)}). Check Error Log for details."
    elif sent:
        message = f"✅ Weekly reports sent to {len(sent)} implementation(s)."
    else:
        message = "ℹ️ Weekly reports: no Implementation currently has a stakeholder opted into 'Weekly Report' — nothing to send."

    frappe.publish_realtime(event="show_alert", message=message, user=notify_user)


@frappe.whitelist()
def send_weekly_reports_for_all_implementations_background(from_date=None, to_date=None):
    """UI-triggered async wrapper — generating+sending a report per implementation
    (GitLab sync, Mistral call, email) can take long enough to exceed a web request's
    timeout once there are more than a handful of implementations, so run it on the long queue.
    Notifies the triggering user via a realtime alert once done, since the job's return
    value otherwise isn't visible anywhere."""
    frappe.has_permission("GitLab Settings", "write", throw=True)
    frappe.enqueue(
        method="phamos.gitlab_integration.generate_weekly_report._send_weekly_reports_and_notify",
        queue="long",
        timeout=60 * 60,
        is_async=True,
        from_date=from_date,
        to_date=to_date,
        notify_user=frappe.session.user,
    )
    return {
        "status": "queued",
        "message": "Weekly customer reports queued as background job",
    }
