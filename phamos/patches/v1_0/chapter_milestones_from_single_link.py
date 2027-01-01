"""Carry each chapter's single GitLab milestone over into its new list (phamos/phamos#2550).

An Implementation Chapter had one link, `gitlab_milestone`. It now lists several in
`gitlab_milestones`. The old field stays for one release, hidden, and keeps its value.
"""

import frappe

CHAPTER = "Implementation Chapter"
ROW = "Implementation Chapter Milestone"


def execute():
	"""Give every chapter with an old link and an empty list one row. Safe to run twice.

	The row is written directly: saving the chapter would run its validations, re-save its
	Implementation and change `modified`, none of which this copy should do. Two chapters that
	share a milestone keep it; the one-chapter rule speaks up when one of them is saved next.
	"""
	with_rows = set(frappe.get_all(ROW, filters={"parenttype": CHAPTER}, pluck="parent"))
	milestones = set(frappe.get_all("GitLab Milestones", pluck="name"))
	for name, milestone in frappe.get_all(
		CHAPTER, filters={"gitlab_milestone": ["is", "set"]}, fields=["name", "gitlab_milestone"], as_list=True
	):
		if name in with_rows or milestone not in milestones:
			continue
		frappe.get_doc(
			{
				"doctype": ROW,
				"parent": name,
				"parenttype": CHAPTER,
				"parentfield": "gitlab_milestones",
				"idx": 1,
				"gitlab_milestone": milestone,
			}
		).db_insert()
