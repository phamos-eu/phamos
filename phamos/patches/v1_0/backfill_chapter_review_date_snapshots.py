import frappe


def execute():
	"""Draft meeting rows seeded before the dates became editable get their seeded dates as *_before,
	so they count as not edited: they follow the Chapter, and submit does not overwrite it."""
	frappe.db.sql(
		"""
		UPDATE `tabStakeholder Meeting Chapter Review` review
		INNER JOIN `tabStakeholder Meeting` meeting ON meeting.name = review.parent
		SET review.planned_start_before = review.planned_start,
			review.target_date_before = review.target_date
		WHERE review.parenttype = 'Stakeholder Meeting'
			AND meeting.docstatus = 0
			AND review.planned_start_before IS NULL
			AND review.target_date_before IS NULL
		"""
	)
