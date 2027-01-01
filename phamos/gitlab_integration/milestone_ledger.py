# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""When each GitLab issue was in which milestone (#2554), one row per time.

The burn-up of a chapter needs it: GitLab Issue only knows the milestone of today. Works like
label_ledger.py, but keeps no user names: the figures are per chapter, never per person.
"""

from datetime import datetime

import frappe
from frappe import _
from frappe.utils import getdate
from rq.timeouts import BaseTimeoutException

from phamos.gitlab_integration.gitlab_utils import (
	_parse_gitlab_datetime,
	get_milestone_events_for_project_issue,
)
from phamos.gitlab_integration.label_ledger import _default_backfill_since

LEDGER_DOCTYPE = "GitLab Issue Milestone Ledger"


def _build_milestone_intervals(events):
	"""Turn GitLab's add/remove events into one interval per time the issue was in a milestone:
	{gitlab_event_id, milestone_id, added_at, removed_at}.

	An issue is in one milestone at a time, and GitLab records a move as a second "add" without a
	"remove": every event ends the interval before it. Events of a milestone deleted in GitLab
	have no milestone any more; they end an interval but start none.
	"""
	events = sorted(events, key=lambda e: (e.get("created_at") or "", e.get("id") or 0))
	intervals = []
	current = None
	for event in events:
		milestone = (event.get("milestone") or {}).get("id")
		milestone = str(milestone) if milestone else None
		added = event.get("action") == "add"
		if added and current and current["milestone_id"] == milestone:
			continue
		event_time = _parse_gitlab_datetime(event.get("created_at"))
		if current:
			current["removed_at"] = event_time
			current = None
		if added and milestone:
			current = {
				"gitlab_event_id": str(event["id"]),
				"milestone_id": milestone,
				"added_at": event_time,
				"removed_at": None,
			}
			intervals.append(current)
	return intervals


def sync_issue_milestone_ledger(issue_doc_name, source="Sync"):
	"""Bring one issue's rows in line with GitLab's full milestone history."""
	issue = frappe.db.get_value("GitLab Issue", issue_doc_name, ["issue_id", "gitlab_project"], as_dict=True)
	project_id = issue and frappe.db.get_value("GitLab Project", issue.gitlab_project, "project_id")
	if not project_id:
		return 0

	events = get_milestone_events_for_project_issue(project_id, issue.issue_id)
	intervals = _build_milestone_intervals(events)
	interval_ids = {interval["gitlab_event_id"] for interval in intervals}
	existing = {
		row.gitlab_event_id: row
		for row in frappe.get_all(
			LEDGER_DOCTYPE,
			filters={"gitlab_issue": issue_doc_name},
			fields=["name", "gitlab_event_id", "added_at", "removed_at"],
		)
	}

	changed = 0
	for row in existing.values():
		# the milestone was deleted in GitLab: keep the row, the issue was in it until then
		if not row.removed_at and row.gitlab_event_id not in interval_ids:
			removed_at = _next_event_time(events, row.added_at)
			frappe.db.set_value(LEDGER_DOCTYPE, row.name, "removed_at", removed_at)
			changed += 1

	for interval in intervals:
		row = existing.get(interval["gitlab_event_id"])
		if row:
			if not row.removed_at and interval["removed_at"]:
				frappe.db.set_value(LEDGER_DOCTYPE, row.name, "removed_at", interval["removed_at"])
				changed += 1
			continue
		try:
			frappe.get_doc(
				{
					"doctype": LEDGER_DOCTYPE,
					"gitlab_issue": issue_doc_name,
					"gitlab_project": issue.gitlab_project,
					"source": source,
					**interval,
				}
			).insert(ignore_permissions=True)  # a background job; only System Managers may write
		except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
			# backfill and a sync job stored the same event at the same time (#2451)
			continue
		changed += 1
	return changed


def _next_event_time(events, added_at):
	"""The first event after `added_at`, else now (UTC, like GitLab's timestamps)."""
	times = [_parse_gitlab_datetime(event.get("created_at")) for event in events]
	return min((time for time in times if time and time > added_at), default=datetime.utcnow())


def milestone_ledger_needs_sync(issue_doc_name, milestone_id, recently_updated=False):
	"""Regular-sync safety net for missed webhooks, decided without calling GitLab: issues touched
	recently, and those whose milestone in GitLab is not the one of their open row. Issues without
	any row are left to the backfill, or the first sync after the deploy would ask GitLab for all."""
	if recently_updated:
		return True
	rows = frappe.get_all(
		LEDGER_DOCTYPE, filters={"gitlab_issue": issue_doc_name}, fields=["milestone_id", "removed_at"]
	)
	current = {row.milestone_id for row in rows if not row.removed_at}
	return bool(rows) and current != ({str(milestone_id)} if milestone_id else set())


def sync_issue_milestone_ledger_job(issue_doc_name, source="Webhook"):
	sync_issue_milestone_ledger(issue_doc_name, source=source)
	frappe.db.commit()


def enqueue_issue_milestone_ledger_sync(issue_doc_name, source="Webhook"):
	frappe.enqueue(
		"phamos.gitlab_integration.milestone_ledger.sync_issue_milestone_ledger_job",
		queue="short",
		job_id=f"milestone_ledger::{issue_doc_name}",
		deduplicate=True,
		enqueue_after_commit=True,
		issue_doc_name=issue_doc_name,
		source=source,
	)


def delete_issue_milestone_ledger(doc, method=None):
	"""GitLab Issue on_trash: the rows link to the issue and would keep it from being deleted."""
	frappe.db.delete(LEDGER_DOCTYPE, {"gitlab_issue": doc.name})


def backfill_milestone_ledger():
	"""One-off fill of the history for every issue that is in a milestone, is open, or was closed
	since 1 January of last year."""
	issues = frappe.get_all(
		"GitLab Issue",
		filters={"deleted_in_gitlab": 0},
		or_filters=[
			["gitlab_milestone", "is", "set"],
			["closed_at", "is", "not set"],
			["closed_at", ">=", getdate(_default_backfill_since())],
		],
		pluck="name",
	)
	synced = 0
	for issue_doc_name in issues:
		try:
			if sync_issue_milestone_ledger(issue_doc_name, source="Backfill"):
				synced += 1
		except BaseTimeoutException:
			# the job ran out of time (#2451): stop, don't log it as this issue's error
			raise
		except Exception:
			frappe.log_error(frappe.get_traceback(), f"Milestone Ledger Backfill Failed - {issue_doc_name}")
		frappe.db.commit()
	return _("Milestone history filled for {0} of {1} issues").format(synced, len(issues))


def _backfill_milestone_ledger_and_notify(notify_user):
	result = backfill_milestone_ledger()
	frappe.publish_realtime(event="show_alert", message=f"✅ {result}", user=notify_user)


@frappe.whitelist()
def backfill_milestone_ledger_background():
	frappe.has_permission("GitLab Settings", "write", throw=True)
	frappe.enqueue(
		"phamos.gitlab_integration.milestone_ledger._backfill_milestone_ledger_and_notify",
		queue="long",
		timeout=4 * 60 * 60,
		job_id="milestone_ledger_backfill",
		deduplicate=True,
		notify_user=frappe.session.user,
	)
	return {"status": "queued", "message": _("Milestone history backfill queued as background job")}
