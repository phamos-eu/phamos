# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.query_builder import DocType
from frappe.query_builder.functions import Max
from frappe.utils import flt, getdate

AGREED_CONTENT_FIELDS = (
	"chapter_title",
	"chapter_introduction",
	"full_chapter_description",
	"planned_start",
	"target_date",
	"estimate_from",
	"estimate_to",
)

REQUIRED_TO_PLAN = (
	"chapter_title",
	"full_chapter_description",
	"planned_start",
	"target_date",
)


class ImplementationChapter(Document):
	def validate(self):
		self.validate_duplicate_chapter_title()
		self.validate_status_transition()
		self.validate_agreed_content_locked()
		self.validate_target_date_after_planned_start()
		self.validate_estimates()
		self.validate_planning_links()
		self.validate_gitlab_milestones()
		self.warn_when_over_wip_limit()

	def on_update(self):
		self.sync_execution_state_to_revision()
		self.sync_module_row_in_implementation()

	def sync_execution_state_to_revision(self):
		"""A Status / Current Level / Target Level edit made directly on the Chapter
		(outside a Stakeholder Meeting) updates the existing current Revision in
		place rather than creating a new one - a fresh Revision is only ever minted
		by Set as Planned or a Stakeholder Meeting. Only applies once the Chapter
		has left Draft and already has a current Revision to update."""
		if self.is_new():
			return

		doc_before_save = self.get_doc_before_save()
		if not doc_before_save or doc_before_save.status == "Draft":
			return

		if (
			self.status == doc_before_save.status
			and self.current_level == doc_before_save.current_level
			and self.target_level == doc_before_save.target_level
		):
			return

		if not self.current_revision:
			return

		frappe.db.set_value(
			"Implementation Chapter Revision",
			self.current_revision,
			{
				"status": self.status,
				"target_level": self.target_level,
				"current_level": self.current_level,
			},
			update_modified=False,
		)

	def sync_module_row_in_implementation(self):
		"""Mirror this Chapter onto its row in the parent Implementation's Modules
		table right away, instead of waiting for someone to open and save the
		Implementation by hand. Reuses the Implementation's own sync methods so a
		brand-new Chapter gets its row created (with Is Required checked) and an
		edited Chapter's levels/dates are pushed through immediately."""
		if not self.implementation:
			return

		frappe.get_doc("Implementation", self.implementation).save(ignore_permissions=True)

	def validate_planning_links(self):
		"""Dependencies and features belong to the same Implementation; no chapter waits for itself (#1970)."""
		chapters = [row.chapter for row in self.get("depends_on", [])]
		if self.name in chapters:
			frappe.throw(frappe._("A chapter cannot depend on itself."))
		_check_links(self, "Implementation Chapter", chapters, frappe._("Chapter"))
		if not self.is_new() and _dependencies_reach(self.name, chapters):
			frappe.throw(frappe._("These dependencies form a loop: a chapter would wait for itself."))
		_check_links(self, "Implementation Feature", [row.feature for row in self.get("features", [])], frappe._("Feature"))

	def validate_gitlab_milestones(self):
		"""A chapter lists each GitLab milestone once, and a milestone sits on one chapter of an Implementation (#2550).

		The cockpit counts a chapter's issues through its milestones; a milestone on two chapters
		would count its issues twice. A milestone that serves two chapters is split in GitLab.
		"""
		names = [row.gitlab_milestone for row in self.get("gitlab_milestones", [])]
		seen = set()
		for name in names:
			if name in seen:
				frappe.throw(frappe._("{0} {1} is listed twice.").format(frappe._("GitLab Milestone"), _milestone_title(name)))
			seen.add(name)
		if not names:
			return
		row = frappe.qb.DocType("Implementation Chapter Milestone")
		chapter = frappe.qb.DocType("Implementation Chapter")
		taken = (
			frappe.qb.from_(row)
			.join(chapter)
			.on(chapter.name == row.parent)
			.select(row.gitlab_milestone, chapter.chapter_title)
			.where(row.parenttype == "Implementation Chapter")
			.where(row.gitlab_milestone.isin(names))
			.where(chapter.implementation == self.implementation)
			.where(chapter.name != (self.name or ""))
			.orderby(chapter.chapter_title)
			.limit(1)
		).run()
		if taken:
			frappe.throw(
				frappe._("GitLab Milestone {0} already belongs to chapter {1}.").format(
					_milestone_title(taken[0][0]), taken[0][1]
				)
			)

	def warn_when_over_wip_limit(self):
		"""Chapters may run in parallel, up to the limit agreed with the customer (#1970).

		Exceeding it is a warning, never a block: the limit is something both sides revisit.
		"""
		if self.status != "In Progress" or not self.implementation:
			return
		before = self.get_doc_before_save()
		if before and before.status == "In Progress":
			return
		limit = frappe.db.get_value("Implementation", self.implementation, "max_parallel_chapters") or 0
		running = frappe.db.count(
			"Implementation Chapter",
			{"implementation": self.implementation, "status": "In Progress", "name": ["!=", self.name or ""]},
		) + 1
		if limit and running > limit:
			frappe.msgprint(
				frappe._("{0} chapters are now in progress, more than the {1} agreed with the customer.").format(
					running, limit
				),
				title=frappe._("Over the agreed limit"),
				indicator="orange",
			)

	def validate_duplicate_chapter_title(self):
		if not self.implementation or not self.chapter_title:
			return

		duplicate = frappe.db.exists(
			"Implementation Chapter",
			{
				"implementation": self.implementation,
				"chapter_title": self.chapter_title,
				"name": ["!=", self.name or ""],
			},
		)
		if duplicate:
			frappe.throw(
				frappe._(
					"A Chapter titled {0} already exists for this {1}. "
					"Chapter titles must be unique within the same Implementation."
				).format(frappe.bold(self.chapter_title), frappe.bold(self.implementation))
			)

	def validate_status_transition(self):
		"""v1 rule: no un-plan. Draft -> Planned may only happen through the
		"Set as Planned" action (which sets current_revision before saving).
		Once Planned, the Chapter may move between Planned / In Progress /
		Blocked (execution status, not agreed content) or terminate as
		Cancelled, but can never go back to Draft. A Draft Chapter may also be
		Cancelled directly. Cancelling a Stakeholder Meeting restores the status
		it had before that meeting, which bypasses these rules."""
		if self.is_new() or frappe.flags.in_stakeholder_meeting_cancel:
			return

		doc_before_save = self.get_doc_before_save()
		if not doc_before_save or doc_before_save.status == self.status:
			return

		previous_status = doc_before_save.status

		if previous_status == "Cancelled":
			frappe.throw(frappe._("A Cancelled Chapter's status cannot be changed."))

		if self.status == "Draft":
			frappe.throw(frappe._("A Chapter cannot be reverted back to Draft once it has left Draft."))

		if previous_status == "Draft":
			if self.status not in ("Planned", "Cancelled"):
				frappe.throw(
					frappe._("A Draft Chapter can only move to Planned or Cancelled, not directly to {0}.").format(
						self.status
					)
				)
			if self.status == "Planned" and not self.current_revision:
				frappe.throw(
					frappe._('Use the "Set as Planned" action to move a Chapter from Draft to Planned.')
				)

	def validate_target_date_after_planned_start(self):
		if not self.planned_start or not self.target_date:
			return

		if self.target_date <= self.planned_start:
			frappe.throw(frappe._("Target Date must be after Planned Start."))

	def validate_estimates(self):
		"""From-to estimates in hours on the chapter and on its milestones (#2553). People set them;
		a milestone's estimate is not checked against the chapter's. Zero means no estimate."""
		if flt(self.estimate_from) > flt(self.estimate_to):
			frappe.throw(frappe._("Estimate To must not be lower than Estimate From."))
		for row in self.get("gitlab_milestones", []):
			if flt(row.estimate_from) > flt(row.estimate_to):
				frappe.throw(
					frappe._("GitLab Milestone {0}: Estimate To must not be lower than Estimate From.").format(
						_milestone_title(row.gitlab_milestone)
					)
				)

	def validate_agreed_content_locked(self):
		"""Once a Chapter leaves Draft, its agreed content is frozen against a direct
		edit on the Chapter. Two exceptions:
		- a submitted Stakeholder Meeting: a Scope Change there pushes its new Revision's
		  content back onto the Chapter, under frappe.flags.in_stakeholder_meeting_submit
		  (and undoes it under frappe.flags.in_stakeholder_meeting_cancel);
		- an Implementation Change both sides agreed to, applied outside a meeting
		  (#2050). Its apply() sets self.flags.from_implementation_change, which a
		  Desk save cannot set (flags is a reserved key)."""
		if (
			self.is_new()
			or self.flags.from_implementation_change
			or frappe.flags.in_stakeholder_meeting_submit
			or frappe.flags.in_stakeholder_meeting_cancel
		):
			return

		doc_before_save = self.get_doc_before_save()
		if not doc_before_save or doc_before_save.status == "Draft":
			return

		changed_labels = []
		for fieldname in AGREED_CONTENT_FIELDS:
			current_value = self.get(fieldname)
			previous_value = doc_before_save.get(fieldname)
			if self.meta.get_field(fieldname).fieldtype in ("Date", "Datetime"):
				current_value = getdate(current_value) if current_value else current_value
				previous_value = getdate(previous_value) if previous_value else previous_value
			elif self.meta.get_field(fieldname).fieldtype == "Float":
				# an empty field arrives as None or "", the database holds 0
				current_value, previous_value = flt(current_value), flt(previous_value)
			if current_value != previous_value:
				changed_labels.append(self.meta.get_label(fieldname))

		if changed_labels:
			frappe.throw(
				frappe._(
					"This Chapter is {0}. Agreed content ({1}) can no longer be edited directly."
				).format(frappe.bold(self.status), ", ".join(changed_labels))
			)


def create_revision_snapshot(chapter):
	"""Freeze the Chapter's current status/levels/content as the next immutable
	Chapter Revision. Shared by set_as_planned() and by a submitted Stakeholder
	Meeting (which first copies any Scope Change proposal onto the Chapter); the
	caller is responsible for pointing the Chapter's current_revision at the
	result."""
	revision = frappe.get_doc(
		{
			"doctype": "Implementation Chapter Revision",
			"implementation_chapter": chapter.name,
			"revision_number": get_next_revision_number(chapter.name),
			"status": chapter.status,
			"target_level": chapter.target_level,
			"current_level": chapter.current_level,
			"chapter_title": chapter.chapter_title,
			"chapter_introduction": chapter.chapter_introduction,
			"full_chapter_description": chapter.full_chapter_description,
			"planned_start": chapter.planned_start,
			"target_date": chapter.target_date,
		}
	)
	revision.insert(ignore_permissions=True)
	return revision


def get_next_revision_number(chapter_name):
	"""Lock the Chapter row first so two concurrent submits for the same Chapter
	can't both read the same highest revision number."""
	frappe.db.get_value("Implementation Chapter", chapter_name, "name", for_update=True)

	revision = DocType("Implementation Chapter Revision")
	last_number = (
		frappe.qb.from_(revision)
		.select(Max(revision.revision_number))
		.where(revision.implementation_chapter == chapter_name)
		.run()[0][0]
	)
	return (last_number or 0) + 1


@frappe.whitelist()
def set_as_planned(name):
	"""Freeze the Chapter's current agreed content as an immutable Revision 1
	and move the Chapter from Draft to Planned."""
	doc = frappe.get_doc("Implementation Chapter", name)
	doc.check_permission("write")

	if doc.status != "Draft":
		frappe.throw(frappe._("Only Draft chapters can be set as Planned."))

	missing_labels = [
		doc.meta.get_label(fieldname) for fieldname in REQUIRED_TO_PLAN if not doc.get(fieldname)
	]
	if missing_labels:
		frappe.throw(
			frappe._("Please fill in the following before setting this Chapter as Planned: {0}").format(
				", ".join(missing_labels)
			)
		)

	doc.status = "Planned"
	revision = create_revision_snapshot(doc)

	doc.current_revision = revision.name
	doc.save(ignore_permissions=True)

	frappe.msgprint(
		frappe._("Created {0} and set it as the current revision of {1}.").format(
			frappe.utils.get_link_to_form("Implementation Chapter Revision", revision.name),
			frappe.utils.get_link_to_form("Implementation Chapter", doc.name),
		),
		title=frappe._("Chapter Planned"),
		indicator="green",
	)

	return {"status": doc.status, "current_revision": doc.current_revision}


@frappe.whitelist()
def get_chapter_history(chapter):
	"""Read-only history for the Chapter's History tab: each Revision together with
	the Progress and Decision of the submitted Stakeholder Meeting Chapter Review
	row that produced it, or else of the latest submitted review of that Revision
	(Revision 1 comes from Set as Planned, not a meeting). Built entirely from
	Implementation Chapter Revision / Stakeholder Meeting Chapter Review - never
	touches Implementation.status_updates."""
	doc = frappe.get_doc("Implementation Chapter", chapter)
	doc.check_permission("read")

	revisions = frappe.get_all(
		"Implementation Chapter Revision",
		filters={"implementation_chapter": chapter},
		fields=[
			"name",
			"revision_number",
			"chapter_title",
			"chapter_introduction",
			"planned_start",
			"target_date",
			"creation",
		],
		order_by="revision_number asc",
	)

	review = DocType("Stakeholder Meeting Chapter Review")
	meeting = DocType("Stakeholder Meeting")
	review_rows = (
		frappe.qb.from_(review)
		.join(meeting)
		.on(review.parent == meeting.name)
		.select(
			review.progress,
			review.current_revision,
			review.previous_revision,
			review.decision,
			review.decision_description,
		)
		.where(
			(review.parenttype == "Stakeholder Meeting")
			& (review.chapter == chapter)
			& (meeting.docstatus == 1)
		)
		.orderby(meeting.meeting_date)
		.orderby(meeting.creation)
		.orderby(review.idx)
		.run(as_dict=True)
	)

	# Rows are oldest first, so the latest review of a Revision wins.
	produced_by_revision = {}
	latest_review_by_revision = {}
	for row in review_rows:
		if not row.current_revision:
			continue
		latest_review_by_revision[row.current_revision] = row
		if row.previous_revision:
			produced_by_revision[row.current_revision] = row

	for revision in revisions:
		revision["is_current"] = revision.name == doc.current_revision
		row = produced_by_revision.get(revision.name) or latest_review_by_revision.get(revision.name)
		revision["progress"] = row.progress if row else None
		revision["decision"] = row.decision if row else None
		revision["decision_description"] = row.decision_description if row else None

	return {
		"current_revision": doc.current_revision,
		"revisions": revisions,
	}


def _milestone_title(name):
	"""GitLab Milestones are named by their GitLab id; people know them by their title."""
	return frappe.db.get_value("GitLab Milestones", name, "title") or name


def _check_links(chapter, doctype, names, label):
	"""Each linked record is listed once, exists, and belongs to the chapter's Implementation.

	One query for all rows; a missing record gets its own message instead of "another implementation".
	"""
	seen = set()
	for name in names:
		if name in seen:
			frappe.throw(frappe._("{0} {1} is listed twice.").format(label, name))
		seen.add(name)
	if not names:
		return
	implementation_of = dict(
		frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", "implementation"], as_list=True)
	)
	for name in names:
		if name not in implementation_of:
			frappe.throw(frappe._("{0} {1} does not exist.").format(label, name))
		if implementation_of[name] != chapter.implementation:
			frappe.throw(frappe._("{0} {1} belongs to another implementation.").format(label, name))


def _dependencies_reach(start_name, chapters):
	"""Whether following Depends On from `chapters` leads back to `start_name`."""
	queue, visited = list(chapters), set()
	while queue:
		name = queue.pop()
		if name == start_name:
			return True
		if name in visited:
			continue
		visited.add(name)
		queue.extend(
			frappe.get_all(
				"Implementation Chapter Dependency",
				filters={"parent": name, "parenttype": "Implementation Chapter"},
				pluck="chapter",
			)
		)
	return False


@frappe.whitelist()
def get_wip_status(implementation):
	"""Chapters and features in progress against the agreed limits, for the Implementation form (#1970)."""
	frappe.has_permission("Implementation", "read", doc=implementation, throw=True)
	limits = frappe.db.get_value(
		"Implementation", implementation, ["max_parallel_chapters", "max_parallel_features"], as_dict=True
	) or {}
	return {
		"chapters": frappe.db.count("Implementation Chapter", {"implementation": implementation, "status": "In Progress"}),
		"max_chapters": limits.get("max_parallel_chapters") or 0,
		"features": frappe.db.count("Implementation Feature", {"implementation": implementation, "status": "In Progress"}),
		"max_features": limits.get("max_parallel_features") or 0,
	}
