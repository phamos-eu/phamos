"""The Fallback Activity Type in Phamos Settings (phamos/phamos#2409).

Activity Type goes back to ERPNext costing: nobody is asked for one, every Timesheet Record gets the
fallback (timesheet_utils.get_fallback_activity_type). The old patch v1_0/add_activity_types_update
disabled every Activity Type, "Execution" included, so old drafts could not be submitted. "Execution"
is enabled again (or created) and becomes the fallback.
"""

import frappe

from phamos.phamos.timesheet_utils import FALLBACK_ACTIVITY_TYPE_FIELD

DEFAULT_FALLBACK_ACTIVITY_TYPE = "Execution"
SETTINGS = "phamos Settings"  # the DocType's real name


def ensure_fallback_activity_type():
	"""Set "Execution" as the fallback when none is set, enabling or creating it first.

	A site that already has a fallback keeps it, even a disabled one: someone chose it, and submitting
	says where to fix it. So this is safe to run again and never undoes a choice.
	"""
	current = frappe.db.get_single_value(SETTINGS, FALLBACK_ACTIVITY_TYPE_FIELD, cache=False)
	if current:
		return current
	name = DEFAULT_FALLBACK_ACTIVITY_TYPE
	if frappe.db.exists("Activity Type", name):
		if frappe.db.get_value("Activity Type", name, "disabled"):
			frappe.db.set_value("Activity Type", name, "disabled", 0)
	else:
		# A patch and after_install run without a user session.
		frappe.get_doc({"doctype": "Activity Type", "activity_type": name}).insert(ignore_permissions=True)
	frappe.db.set_single_value(SETTINGS, FALLBACK_ACTIVITY_TYPE_FIELD, name)
	return name


def after_install():
	ensure_fallback_activity_type()
