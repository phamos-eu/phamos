# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

import json

import frappe
from frappe.model.document import Document
from frappe.utils import cint, formatdate, getdate

from phamos.phamos.doctype.implementation.implementation import compute_next_review_due
from phamos.phamos.doctype.implementation_baseline.implementation_baseline import create_baseline
from phamos.phamos.doctype.implementation_change.implementation_change import (
	apply_agreed_changes_of_meeting,
	record_meeting_chapter_changes,
)
from phamos.phamos.doctype.implementation_chapter.implementation_chapter import (
	create_revision_snapshot,
)
# a joint planning session that applies the agreed plan changes and sets a new baseline (#1971)
from phamos.setup.implementation_cockpit import PLANNING_MEETING_TYPE

ATTENDEE_ORGANISATIONS = ("Internal", "Customer")

CHAPTER_REVIEW_STATUSES = ("Planned", "In Progress", "Blocked")
PROPOSED_CONTENT_REQUIRED = (
	"proposed_chapter_title",
	"proposed_full_chapter_description",
	"proposed_planned_start",
	"proposed_target_date",
)
# Chapter fields a submit may change, restored from submit_snapshot on cancel.
CHAPTER_SNAPSHOT_FIELDS = (
	"status",
	"current_level",
	"target_level",
	"current_revision",
	"last_meeting",
	"last_reviewed_on",
	"decision",
	"decision_description",
	"chapter_title",
	"chapter_introduction",
	"full_chapter_description",
	"planned_start",
	"target_date",
)
# Chapter dates a review row may change; each has a *_before field on the row.
CHAPTER_DATE_FIELDS = ("planned_start", "target_date")
IMPLEMENTATION_SNAPSHOT_FIELDS = ("last_stakeholder_meeting", "last_reviewed_on", "next_review_due")
# Chapter fields read to fill a Chapter Review row.
CHAPTER_REVIEW_SOURCE_FIELDS = (
	"name",
	"implementation",
	"chapter_title",
	"current_revision",
	"status",
	"current_level",
	"target_level",
	"planned_start",
	"target_date",
	"last_meeting",
	"last_reviewed_on",
)


class StakeholderMeeting(Document):
	def before_insert(self):
		self.seed_attendees_from_implementation()
		self.seed_chapter_reviews_from_implementation()

	def onload(self):
		# Show the Chapters' current dates when a draft is opened, not only after its next save.
		if self.docstatus == 0:
			self.refresh_chapter_review_dates()

	def validate(self):
		self.validate_chapter_reviews()
		if self.docstatus == 0 or getattr(self, "_action", None) == "submit":
			self.refresh_chapter_review_dates()

	@frappe.whitelist()
	def fetch_from_implementation(self):
		"""Fill attendees and chapter reviews as soon as the Implementation is
		picked, so the chair sees them before the first save. Replaces any rows
		seeded for a previously picked Implementation."""
		if self.name and frappe.db.exists(self.doctype, self.name):
			frappe.throw(frappe._("Attendees and Chapter Reviews are only filled in before the first save."))
		if self.implementation:
			frappe.has_permission("Implementation", "read", self.implementation, throw=True)

		self.set("attendees", [])
		self.set("chapter_reviews", [])
		self.seed_attendees_from_implementation()
		self.seed_chapter_reviews_from_implementation()

	def validate_chapter_reviews(self):
		"""Each Chapter may be reviewed once per meeting and must belong to this
		meeting's Implementation. Rows the chair added by hand get the same
		snapshot a seeded row would have, so submit can tell what was changed in
		the meeting."""
		seen = set()
		for row in self.chapter_reviews:
			if row.chapter in seen:
				frappe.throw(frappe._("Chapter {0} is reviewed more than once.").format(row.chapter))
			seen.add(row.chapter)

			chapter = frappe.db.get_value(
				"Implementation Chapter", row.chapter, CHAPTER_REVIEW_SOURCE_FIELDS, as_dict=True
			)
			if not chapter:
				continue
			if chapter.implementation != self.implementation:
				frappe.throw(
					frappe._("Chapter {0} does not belong to Implementation {1}.").format(
						row.chapter, self.implementation
					)
				)

			if self.docstatus == 0 and not row.chapter_status_before:
				if not row.current_level and not row.target_level:
					row.current_level = chapter.current_level
					row.target_level = chapter.target_level
				row.update(self.get_chapter_review_snapshot(chapter))

	def refresh_chapter_review_dates(self):
		"""Keep each row's planned dates in step with its Chapter until submit, so a date
		changed on the Implementation shows up here. A date edited in this meeting (it no
		longer matches its *_before value) is kept and is written to the Chapter on submit."""
		chapter_names = [row.chapter for row in self.chapter_reviews if row.chapter]
		if not chapter_names:
			return

		live_dates = {
			chapter.name: chapter
			for chapter in frappe.get_all(
				"Implementation Chapter",
				filters={"name": ["in", chapter_names]},
				fields=["name", *CHAPTER_DATE_FIELDS],
			)
		}
		for row in self.chapter_reviews:
			chapter = live_dates.get(row.chapter)
			if not chapter:
				continue
			for fieldname in CHAPTER_DATE_FIELDS:
				if as_date(row.get(fieldname)) == as_date(row.get(f"{fieldname}_before")):
					row.set(fieldname, chapter.get(fieldname))
				row.set(f"{fieldname}_before", chapter.get(fieldname))

	def before_submit(self):
		missing = [row.chapter_title or row.chapter for row in self.chapter_reviews if not row.progress]
		if missing:
			frappe.throw(
				frappe._("Please set Progress for every Chapter Review before submitting: {0}").format(
					", ".join(missing)
				)
			)
		self.validate_proposed_content_for_scope_changes()
		self.validate_not_dated_before_last_meeting()

	def validate_not_dated_before_last_meeting(self):
		"""Review dates on the Implementation and its Chapters come from the last
		submitted meeting, and cancelling follows submit order, so meetings must be
		submitted in date order."""
		last_reviewed_on = frappe.db.get_value("Implementation", self.implementation, "last_reviewed_on")
		if last_reviewed_on and getdate(self.meeting_date) < getdate(last_reviewed_on):
			frappe.throw(
				frappe._("Meeting Date cannot be before the last submitted meeting on {0}.").format(
					formatdate(last_reviewed_on)
				)
			)

	def validate_proposed_content_for_scope_changes(self):
		"""A Chapter Review flagged with Scope Change must have its proposed
		content filled in before submit, since that content becomes the new
		Chapter Revision."""
		review_meta = frappe.get_meta("Stakeholder Meeting Chapter Review")
		for row in self.chapter_reviews:
			if not row.scope_change:
				continue

			missing_labels = [
				review_meta.get_label(fieldname)
				for fieldname in PROPOSED_CONTENT_REQUIRED
				if not row.get(fieldname)
			]
			if missing_labels:
				frappe.throw(
					frappe._(
						"Please fill in the following proposed content for the Scope Change on Chapter {0}: {1}"
					).format(row.chapter_title or row.chapter, ", ".join(missing_labels))
				)

	def on_submit(self):
		"""Saving a Chapter (in sync_chapter_reviews_to_chapters) and saving the
		Implementation (in advance_implementation_review_cadence) both cascade
		into an Implementation.save(), which would otherwise log a new
		Implementation status history entry for today. That history is meant to
		capture deliberate Implementation-level status entries, not a side
		effect of a meeting, so it is suppressed for this whole submit via
		frappe.flags."""
		frappe.flags.in_stakeholder_meeting_submit = True
		try:
			self.sync_chapter_reviews_to_chapters()
			self.advance_implementation_review_cadence()
			self.record_and_apply_plan_changes()
		finally:
			frappe.flags.in_stakeholder_meeting_submit = False

	def record_and_apply_plan_changes(self):
		"""Plan changes of this meeting (#1971). Every meeting records the chapter content it changed.
		A Planning meeting also applies the changes both sides agreed for it and sets a new baseline.
		Cancelling the meeting undoes neither, by design: a correction is a new change."""
		record_meeting_chapter_changes(self)
		if self.meeting_type == PLANNING_MEETING_TYPE:
			apply_agreed_changes_of_meeting(self)
			create_baseline(self.implementation, stakeholder_meeting=self.name, baseline_date=self.meeting_date)

	def before_cancel(self):
		"""Cancelling restores what this meeting's submit overwrote, which is only
		correct while no later meeting has built on top of it."""
		last_meeting = frappe.db.get_value("Implementation", self.implementation, "last_stakeholder_meeting")
		if last_meeting and last_meeting != self.name:
			frappe.throw(
				frappe._("Please cancel the later Stakeholder Meeting {0} first.").format(
					frappe.utils.get_link_to_form("Stakeholder Meeting", last_meeting)
				)
			)

		for row in self.chapter_reviews:
			chapter_last_meeting = frappe.db.get_value("Implementation Chapter", row.chapter, "last_meeting")
			if chapter_last_meeting and chapter_last_meeting != self.name:
				frappe.throw(
					frappe._("Chapter {0} was reviewed again in {1}. Please cancel that meeting first.").format(
						row.chapter, frappe.utils.get_link_to_form("Stakeholder Meeting", chapter_last_meeting)
					)
				)
			self.validate_unchanged_since_submit(
				"Implementation Chapter", row.chapter, row.submit_snapshot, CHAPTER_SNAPSHOT_FIELDS
			)

		self.validate_unchanged_since_submit(
			"Implementation", self.implementation, self.implementation_snapshot, IMPLEMENTATION_SNAPSHOT_FIELDS
		)

	def validate_unchanged_since_submit(self, doctype, name, snapshot, fieldnames):
		"""Cancel writes back the values from before submit. Refuse when one of them
		was edited after submit, instead of silently wiping that edit."""
		after = json.loads(snapshot).get("after") if snapshot else None
		if not after:
			return

		live = get_db_snapshot(doctype, name, fieldnames)
		meta = frappe.get_meta(doctype)
		changed = [
			meta.get_label(fieldname) for fieldname in fieldnames if live.get(fieldname) != after.get(fieldname)
		]
		if changed:
			frappe.throw(
				frappe._(
					"{0} was edited after this meeting was submitted ({1}). Please undo those edits before cancelling."
				).format(frappe.utils.get_link_to_form(doctype, name), ", ".join(changed))
			)

	def on_cancel(self):
		"""Undo this meeting's submit: put each Chapter and the Implementation back
		the way they were and delete the Revisions it created."""
		frappe.flags.in_stakeholder_meeting_cancel = True
		try:
			self.revert_chapter_reviews()
			self.revert_implementation_review_cadence()
		finally:
			frappe.flags.in_stakeholder_meeting_cancel = False

	def revert_chapter_reviews(self):
		for row in reversed(self.chapter_reviews):
			if not row.submit_snapshot:
				continue

			chapter = frappe.get_doc("Implementation Chapter", row.chapter)
			chapter.update(get_snapshot_before(row.submit_snapshot))
			chapter.save(ignore_permissions=True)

			if row.previous_revision:
				created_revision = row.current_revision
				row.db_set(
					{"current_revision": row.previous_revision, "previous_revision": None},
					update_modified=False,
				)
				frappe.delete_doc("Implementation Chapter Revision", created_revision, ignore_permissions=True)

	def revert_implementation_review_cadence(self):
		if not self.implementation_snapshot:
			return

		implementation = frappe.get_doc("Implementation", self.implementation)
		implementation.update(get_snapshot_before(self.implementation_snapshot))
		implementation.save(ignore_permissions=True)

	def sync_chapter_reviews_to_chapters(self):
		created_revisions = []
		for row in self.chapter_reviews:
			if not row.chapter:
				continue

			chapter = frappe.get_doc("Implementation Chapter", row.chapter)
			snapshot_before = get_db_snapshot("Implementation Chapter", row.chapter, CHAPTER_SNAPSHOT_FIELDS)

			# Only push a level the chair actually changed in this meeting, so a newer
			# live edit on the Chapter isn't overwritten by the value seeded at creation.
			# A cleared level saves as 0 and is ignored rather than wiping the Chapter's level.
			levels_before = (cint(chapter.current_level), cint(chapter.target_level))
			if cint(row.current_level) and cint(row.current_level) != cint(row.current_level_before):
				chapter.current_level = row.current_level
			if cint(row.target_level) and cint(row.target_level) != cint(row.target_level_before):
				chapter.target_level = row.target_level
			level_changed = (cint(chapter.current_level), cint(chapter.target_level)) != levels_before

			# Same rule for the planned dates: write only a date edited in this meeting.
			# A cleared date is ignored rather than wiping the Chapter's date.
			dates_before = tuple(as_date(chapter.get(fieldname)) for fieldname in CHAPTER_DATE_FIELDS)
			for fieldname in CHAPTER_DATE_FIELDS:
				if row.get(fieldname) and as_date(row.get(fieldname)) != as_date(row.get(f"{fieldname}_before")):
					chapter.set(fieldname, as_date(row.get(fieldname)))
			dates_changed = tuple(as_date(chapter.get(fieldname)) for fieldname in CHAPTER_DATE_FIELDS) != dates_before

			if row.chapter_status_after:
				chapter.status = row.chapter_status_after
			chapter.last_meeting = self.name
			chapter.last_reviewed_on = self.meeting_date
			if row.decision:
				chapter.decision = row.decision
			if row.decision_description:
				chapter.decision_description = row.decision_description

			if row.scope_change:
				chapter.chapter_title = row.proposed_chapter_title
				chapter.chapter_introduction = row.proposed_chapter_introduction
				chapter.full_chapter_description = row.proposed_full_chapter_description
				chapter.planned_start = row.proposed_planned_start
				chapter.target_date = row.proposed_target_date

			new_revision_name = None
			if row.scope_change or level_changed or dates_changed:
				new_revision_name = create_revision_snapshot(chapter).name

			if new_revision_name:
				chapter.current_revision = new_revision_name

			chapter.save(ignore_permissions=True)

			row_updates = {
				"submit_snapshot": frappe.as_json(
					{
						"before": snapshot_before,
						"after": get_db_snapshot("Implementation Chapter", row.chapter, CHAPTER_SNAPSHOT_FIELDS),
					}
				)
			}
			if new_revision_name:
				row_updates.update(previous_revision=row.current_revision, current_revision=new_revision_name)
				created_revisions.append((chapter.name, new_revision_name))
			elif chapter.current_revision and row.current_revision != chapter.current_revision:
				# Record the Revision actually reviewed, e.g. when the row was added
				# while the Chapter was still Draft, so the Chapter history shows it.
				row_updates["current_revision"] = chapter.current_revision
			row.db_set(row_updates, update_modified=False)

		self.notify_created_revisions(created_revisions)

	def advance_implementation_review_cadence(self):
		"""Record this submitted meeting as the Implementation's latest review
		and, if a Review Cadence is configured, push Next Review Due forward
		from this meeting's date. Only ever runs off an actual submit - nothing
		here runs on a schedule, so overdue only ever clears through a real
		review, and a later calendar integration remains free to own actual
		scheduling."""
		if not self.implementation:
			return

		implementation = frappe.get_doc("Implementation", self.implementation)
		snapshot_before = get_db_snapshot("Implementation", self.implementation, IMPLEMENTATION_SNAPSHOT_FIELDS)
		implementation.last_stakeholder_meeting = self.name
		implementation.last_reviewed_on = self.meeting_date
		if implementation.review_cadence:
			implementation.next_review_due = compute_next_review_due(
				self.meeting_date, implementation.review_cadence
			)
		implementation.save(ignore_permissions=True)

		self.db_set(
			"implementation_snapshot",
			frappe.as_json(
				{
					"before": snapshot_before,
					"after": get_db_snapshot("Implementation", self.implementation, IMPLEMENTATION_SNAPSHOT_FIELDS),
				}
			),
			update_modified=False,
		)

	def notify_created_revisions(self, created_revisions):
		"""Tell the chair what this submit actually created, with links, instead
		of the meeting appearing to submit silently."""
		if not created_revisions:
			return

		lines = [
			frappe._("{0} → new revision {1}").format(
				frappe.utils.get_link_to_form("Implementation Chapter", chapter_name),
				frappe.utils.get_link_to_form("Implementation Chapter Revision", revision_name),
			)
			for chapter_name, revision_name in created_revisions
		]
		frappe.msgprint(
			"<br>".join(lines),
			title=frappe._("Chapter Revisions Created"),
			indicator="green",
		)

	def seed_attendees_from_implementation(self):
		"""Snapshot the Implementation's Internal and Customer stakeholders as
		attendee rows. Third Party stakeholders are skipped. Runs once, on
		creation, so the chair can freely remove rows afterwards without them
		being re-added on a later save."""
		if not self.implementation or self.attendees:
			return

		stakeholders = frappe.get_all(
			"Implementation Stakeholder",
			filters={"parent": self.implementation, "parenttype": "Implementation"},
			fields=[
				"contact",
				"full_name",
				"email",
				"stakeholder_organisation",
				"stakeholder_type",
				"stakeholder_position",
			],
		)
		for stakeholder in stakeholders:
			if stakeholder.stakeholder_organisation not in ATTENDEE_ORGANISATIONS:
				continue
			self.append("attendees", stakeholder)

	def seed_chapter_reviews_from_implementation(self):
		"""Seed one review row per Planned/In Progress/Blocked Chapter, pinned to
		that Chapter's current revision and current/target level at the time of
		the meeting. Runs once, on creation; the chair can remove seeded rows
		and add other Chapters manually afterwards."""
		if not self.implementation or self.chapter_reviews:
			return

		chapters = frappe.get_all(
			"Implementation Chapter",
			filters={"implementation": self.implementation, "status": ["in", CHAPTER_REVIEW_STATUSES]},
			fields=list(CHAPTER_REVIEW_SOURCE_FIELDS),
		)
		for chapter in chapters:
			self.append("chapter_reviews", self.get_new_chapter_review_values(chapter))

	def get_new_chapter_review_values(self, chapter):
		"""A fresh review row for this Chapter: its live levels plus the snapshot going into the meeting."""
		return {
			"chapter": chapter.name,
			"current_level": chapter.current_level,
			"target_level": chapter.target_level,
			**self.get_chapter_review_snapshot(chapter),
		}

	def get_chapter_review_snapshot(self, chapter):
		"""The Chapter's state going into this meeting, as stored on its review row."""
		drift_detected, drift_details = self.detect_chapter_drift(chapter)
		return {
			"chapter_title": chapter.chapter_title,
			"current_revision": chapter.current_revision,
			"chapter_status_before": chapter.status,
			"current_level_before": chapter.current_level,
			"target_level_before": chapter.target_level,
			"planned_start": chapter.planned_start,
			"target_date": chapter.target_date,
			"planned_start_before": chapter.planned_start,
			"target_date_before": chapter.target_date,
			"drift_detected": drift_detected,
			"drift_details": drift_details,
		}

	def detect_chapter_drift(self, chapter):
		"""Compare this Chapter's live levels, status, and planned dates to the
		snapshot recorded on its own last submitted Stakeholder Meeting review
		row, so the PM can explain what changed between customer reviews. A
		Chapter with no prior submitted meeting has nothing to drift from and is
		never flagged."""
		if not chapter.last_meeting:
			return 0, ""

		last_row = frappe.db.get_value(
			"Stakeholder Meeting Chapter Review",
			{"parent": chapter.last_meeting, "chapter": chapter.name},
			[
				"current_level",
				"target_level",
				"chapter_status_after",
				"chapter_status_before",
				"planned_start",
				"target_date",
			],
			as_dict=True,
		)
		if not last_row:
			return 0, ""

		last_status = last_row.chapter_status_after or last_row.chapter_status_before

		changes = []
		if chapter.current_level != last_row.current_level:
			changes.append(
				frappe._("Current Level: {0} → {1}").format(last_row.current_level, chapter.current_level)
			)
		if chapter.target_level != last_row.target_level:
			changes.append(
				frappe._("Target Level: {0} → {1}").format(last_row.target_level, chapter.target_level)
			)
		if last_status and chapter.status != last_status:
			changes.append(frappe._("Status: {0} → {1}").format(last_status, chapter.status))
		if chapter.planned_start != last_row.planned_start:
			changes.append(
				frappe._("Planned Start: {0} → {1}").format(
					formatdate(last_row.planned_start) if last_row.planned_start else "-",
					formatdate(chapter.planned_start) if chapter.planned_start else "-",
				)
			)
		if chapter.target_date != last_row.target_date:
			changes.append(
				frappe._("Target Date: {0} → {1}").format(
					formatdate(last_row.target_date) if last_row.target_date else "-",
					formatdate(chapter.target_date) if chapter.target_date else "-",
				)
			)

		if not changes:
			return 0, ""

		last_reviewed = formatdate(chapter.last_reviewed_on) if chapter.last_reviewed_on else None
		heading = (
			frappe._("Changed since the last submitted meeting on {0}:").format(last_reviewed)
			if last_reviewed
			else frappe._("Changed since the last submitted meeting:")
		)
		return 1, heading + " " + "; ".join(changes)


@frappe.whitelist()
def get_chapter_review_row(implementation, chapter):
	"""Values for a Chapter Review row the chair adds or changes by hand, so its
	dates, levels and revision show before saving."""
	frappe.has_permission("Implementation Chapter", "read", chapter, throw=True)
	chapter_values = frappe.db.get_value(
		"Implementation Chapter", chapter, CHAPTER_REVIEW_SOURCE_FIELDS, as_dict=True
	)
	if not chapter_values or chapter_values.implementation != implementation:
		frappe.throw(
			frappe._("Chapter {0} does not belong to Implementation {1}.").format(chapter, implementation)
		)

	meeting = frappe.new_doc("Stakeholder Meeting")
	meeting.implementation = implementation
	return meeting.get_new_chapter_review_values(chapter_values)


def as_date(value):
	"""getdate() that keeps an empty value empty instead of returning today."""
	return getdate(value) if value else None


def get_db_snapshot(doctype, name, fieldnames):
	"""Stored field values, round-tripped through JSON so they compare equal to a saved snapshot."""
	return json.loads(frappe.as_json(frappe.db.get_value(doctype, name, list(fieldnames), as_dict=True)))


def get_snapshot_before(snapshot):
	snapshot = json.loads(snapshot)
	# Meetings submitted before the snapshot held both sides stored only the "before" values.
	return snapshot.get("before", snapshot)
