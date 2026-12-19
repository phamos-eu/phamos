import math

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt

# Value Add and Percent Billable are whole numbers from 0 to 100 (#2407). The steps in Phamos Settings
# only suggest values; when the table is empty the dialogs offer these.
DEFAULT_PERCENT_STEPS = (0, 25, 50, 75, 100)


def parse_percent(value):
	"""A typed percentage as a whole number, or None when it is not a whole number from 0 to 100.

	Accepts 50, "50", " 50 " and 50.0; refuses "", None, "abc", "nan", "inf", 12.5, -1 and 101.
	"""
	if value is None or isinstance(value, bool):
		return None
	text = cstr(value).strip()
	if not text:
		return None
	try:
		number = float(text)
	except ValueError:
		return None
	# float() also reads "nan" and "inf", which int() can't convert.
	if not math.isfinite(number) or number != int(number) or not 0 <= number <= 100:
		return None
	return int(number)


def normalize_percent_billable(value):
	"""Percent Billable as a whole number; empty or not a number counts as 0, as it always did.

	Anything else (12.5, 150, -5) is returned unchanged so validation can refuse it.
	"""
	try:
		float(cstr(value).strip())
	except ValueError:
		return 0
	parsed = parse_percent(value)
	return value if parsed is None else parsed


def get_percent_steps_list():
	"""The step buttons from Phamos Settings, ascending, each 0–100 once; the default steps when none are set."""
	rows = frappe.get_all(
		"Timesheet Percent Step",
		filters={"parentfield": "timesheet_percent_steps"},
		pluck="percent",
		order_by="idx asc",
	)
	steps = sorted({p for p in (parse_percent(row) for row in rows) if p is not None})
	return steps or list(DEFAULT_PERCENT_STEPS)


@frappe.whitelist()
def get_percent_steps():
	"""Step buttons for Value Add and Percent Billable in every timesheet dialog (#2407).

	Only numbers, nothing confidential, so every logged-in user may read them; Guest is refused by
	frappe.whitelist's default.
	"""
	return get_percent_steps_list()


# Presets when the Project has no Percent Billable of its own (#1896): phamos' own projects bill
# nothing, customer projects (a Customer, not Is Internal Project) bill everything.
DEFAULT_PERCENT_BILLABLE = "0"
CUSTOMER_PERCENT_BILLABLE = "100"
PROJECT_BILLING_FIELDS = ("percent_billable", "customer", "custom_is_internal_project")


def percent_billable_preset(project_value, customer=None, is_internal=0):
    """The Project's own Percent Billable; when it has none, 100 for a customer project and 0 for
    an internal one or one without a Customer (#1896)."""
    value = cstr(project_value).strip()
    if value:
        return value
    if customer and not cint(is_internal):
        return CUSTOMER_PERCENT_BILLABLE
    return DEFAULT_PERCENT_BILLABLE


def project_percent_billable_preset(project_row):
    """percent_billable_preset for a Project row holding PROJECT_BILLING_FIELDS."""
    row = project_row or {}
    return percent_billable_preset(
        row.get("percent_billable"), row.get("customer"), row.get("custom_is_internal_project")
    )


def percent_billable_or_preset(percent_billable, project):
    """The Percent Billable that was entered, or the project's preset when none was sent."""
    if percent_billable in (None, ""):
        percent_billable = billing_context(project)["percent_billable"]
    return normalize_percent_billable(percent_billable)


def billing_context(project):
    """Preset for Percent Billable: the Project's own value; when it has none, 100 for a customer
    project and 0 for phamos' own (percent_billable_preset).

    Percent Billable can be set on every project, internal ones included, because external people
    may bill there too (#1031, revised decision 2).
    """
    row = frappe.db.get_value("Project", project, PROJECT_BILLING_FIELDS, as_dict=True) if project else None
    return {"percent_billable": project_percent_billable_preset(row)}


@frappe.whitelist()
def get_billing_context(project):
    """billing_context for the Timesheet Record form and the panels; needs read access to the Project."""
    frappe.has_permission("Project", "read", project, throw=True)
    return billing_context(project)


def value_add_in_billing():
    """Phamos Settings switch: does Value Add reduce billable hours? On unless switched off (#1746)."""
    value = frappe.db.get_single_value("Phamos Settings", "value_add_in_billing")
    return True if value is None else bool(cint(value))


def compute_billable_hours(actual_time, percent_billable, value_add):
    """Billable hours of a record: actual time × Percent Billable, × Value Add when the switch is on (#1746).

    `actual_time` is in seconds, the two ratings in percent (0–100, as strings or numbers).
    """
    hours = flt(actual_time) / 3600 * flt(percent_billable) / 100
    if value_add_in_billing():
        hours *= flt(value_add if value_add not in (None, "") else 100) / 100
    return hours


def billable_seconds_term(table):
    """Query-builder term for billable seconds: the stored Billable Hours of submitted records, a live
    estimate (same formula, current switch) for drafts, which have nothing stored yet (#1746)."""
    from frappe.query_builder import Case

    live = table.actual_time * table.percent_billable / 100
    if value_add_in_billing():
        live = live * table.value_add / 100
    return Case().when(table.docstatus == 1, table.billable_hours * 3600).else_(live)


def billable_seconds_sql(alias):
    """billable_seconds_term for raw SQL, `alias` being the Timesheet Record table alias."""
    live = f"{alias}.actual_time * {alias}.percent_billable / 100"
    if value_add_in_billing():
        live += f" * {alias}.value_add / 100"
    return f"CASE WHEN {alias}.docstatus = 1 THEN {alias}.billable_hours * 3600 ELSE {live} END"


# Activity Type goes back to ERPNext costing (#2409): nobody is asked for one any more. Every
# Timesheet Record gets the fallback from Phamos Settings → Timesheet Settings, and ERPNext takes
# the costing rate on the Timesheet row from it.
FALLBACK_ACTIVITY_TYPE_FIELD = "fallback_activity_type"


def is_enabled_activity_type(activity_type):
	"""True when `activity_type` names an Activity Type that exists and is not disabled."""
	if not activity_type:
		return False
	disabled = frappe.db.get_value("Activity Type", activity_type, "disabled")
	return disabled is not None and not cint(disabled)


def get_fallback_activity_type(throw=False):
	"""The Activity Type for Timesheet Records: the fallback in Phamos Settings, if it is enabled.

	Without one (not set, deleted or disabled) it returns None, or with `throw` raises an error that
	says which of the three it is and where to fix it.
	"""
	# Not cached, so a fallback changed earlier in the same request counts.
	activity_type = frappe.db.get_single_value("phamos Settings", FALLBACK_ACTIVITY_TYPE_FIELD, cache=False)
	if is_enabled_activity_type(activity_type):
		return activity_type
	if not throw:
		return None
	if activity_type and frappe.db.exists("Activity Type", activity_type):
		frappe.throw(
			_(
				"The Fallback Activity Type {0} is disabled. Please enable it, or pick another one in Phamos Settings → Timesheet Settings."
			).format(activity_type),
			title=_("Fallback Activity Type"),
		)
	if activity_type:
		# Set, but the Activity Type is gone (e.g. renamed or deleted past the link check).
		frappe.throw(
			_(
				"The Fallback Activity Type {0} does not exist. Please pick another one in Phamos Settings → Timesheet Settings."
			).format(activity_type),
			title=_("Fallback Activity Type"),
		)
	frappe.throw(
		_("No Fallback Activity Type is set. Please pick one in Phamos Settings → Timesheet Settings."),
		title=_("Fallback Activity Type"),
	)
