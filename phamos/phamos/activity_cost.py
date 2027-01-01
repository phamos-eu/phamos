# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Activity Cost from the Employment Contract (phamos/phamos#2411).

ERPNext costs a Timesheet row with the Activity Cost of (employee, Activity Type). Every Timesheet
Record carries the Fallback Activity Type from Phamos Settings (#2409), so one Activity Cost per
employee is enough: its costing rate is the contract's yearly cost divided by the contract's yearly
working hours.

The rate is derived from salary, so it is personal data:
- nothing here logs, prints or returns a rate or a salary; results name employees and reasons only;
- Activity Cost is readable only by HR Manager, Accounts Manager and System Manager, and the costing
  fields of Timesheets sit on permlevel 1 (phamos.setup.activity_cost_privacy).

Automation (contract events, daily job) runs only while the switch in Phamos Settings is on; the
button "Update Activity Costs" works regardless.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from phamos.phamos.timesheet_utils import get_fallback_activity_type

SETTINGS = "phamos Settings"  # the DocType's real name
SYNC_SWITCH_FIELD = "sync_activity_cost_from_contract"
SURCHARGE_FIELD = "employer_cost_surcharge"
WEEKS_PER_YEAR = 52
SAVEPOINT = "activity_cost_sync"
MANAGER_ROLES = ("System Manager", "HR Manager")

# Reasons a rate cannot be worked out; the summary shows them next to the employee.
REASON_NO_HOURS = "no weekly hours"
REASON_NO_WORKING_DAYS = "no working days per week"
REASON_NO_WORKING_TIME = "no working hours left after leave"
REASON_NO_AMOUNT = "no monthly amount"
REASON_ERROR = "error, see Error Log"

# Only the fields the formula needs; never passed on, never logged.
CONTRACT_FIELDS = (
	"name",
	"employee",
	"contract_type",
	"effective_from",
	"valid_until",
	"base_monthly_gross",
	"weekly_hours",
	"working_days_per_week",
	"leave_days_per_year",
)


def sync_is_on():
	return bool(cint(frappe.db.get_single_value(SETTINGS, SYNC_SWITCH_FIELD, cache=False)))


def get_surcharge():
	return flt(frappe.db.get_single_value(SETTINGS, SURCHARGE_FIELD, cache=False))


def yearly_working_hours(contract):
	"""Contract hours per year: 52 weeks minus the leave days, a leave day being one average working day.

	Returns (hours, None), or (None, reason) when the contract has no usable working time.
	An External contract has no leave entitlement (its leave fields are 0), so it works 52 weeks.
	"""
	weekly_hours = flt(contract.get("weekly_hours"))
	if weekly_hours <= 0:
		return None, REASON_NO_HOURS
	leave_days = flt(contract.get("leave_days_per_year"))
	leave_hours = 0
	if leave_days > 0:
		working_days = flt(contract.get("working_days_per_week"))
		if working_days <= 0:
			return None, REASON_NO_WORKING_DAYS
		leave_hours = leave_days * weekly_hours / working_days
	hours = weekly_hours * WEEKS_PER_YEAR - leave_hours
	if hours <= 0:
		return None, REASON_NO_WORKING_TIME
	return hours, None


def compute_costing_rate(contract, surcharge=0):
	"""Hourly costing rate in company currency, or (None, reason).

	base_monthly_gross × 12 × (1 + surcharge/100) ÷ yearly working hours. The employer surcharge
	(social security and the like) applies to employed contracts only: an External contract's agreed
	amount is already the full cost.
	"""
	monthly = flt(contract.get("base_monthly_gross"))
	if monthly <= 0:
		return None, REASON_NO_AMOUNT
	hours, reason = yearly_working_hours(contract)
	if reason:
		return None, reason
	factor = 1 if contract.get("contract_type") == "External" else 1 + flt(surcharge) / 100
	return monthly * 12 * factor / hours, None


def get_applying_contract(employee, on_date=None):
	"""The submitted contract that applies to `employee` on `on_date` (today), with the formula fields.

	The same rule as employment_contract.get_active_contract: decided by the dates, not by the
	stored Status, which the daily job only moves on once a day. Contracts never overlap.
	"""
	on_date = getdate(on_date or nowdate())
	contracts = frappe.get_all(
		"Employment Contract",
		filters={"employee": employee, "docstatus": 1, "effective_from": ("<=", on_date)},
		fields=list(CONTRACT_FIELDS),
		order_by="effective_from desc",
		limit=1,
	)
	if not contracts:
		return None
	contract = contracts[0]
	if contract.valid_until and getdate(contract.valid_until) < on_date:
		return None
	return contract


def write_costing_rate(employee, activity_type, rate):
	"""Create or update the Activity Cost of (employee, activity_type); only `costing_rate` changes.

	Returns "created", "updated" or "unchanged". The billing rate of an existing Activity Cost is
	never touched; a new one starts with ERPNext's default (0).
	"""
	precision = frappe.get_precision("Activity Cost", "costing_rate") or 2
	rate = flt(rate, precision)
	name = frappe.db.get_value("Activity Cost", {"employee": employee, "activity_type": activity_type})
	# ignore_permissions: the callers already checked who may start this (HR Manager / System
	# Manager, or the contract's own submit), and the daily job runs without a user.
	if name:
		doc = frappe.get_doc("Activity Cost", name)
		if flt(doc.costing_rate, precision) == rate:
			return "unchanged"
		doc.costing_rate = rate
		doc.save(ignore_permissions=True)
		return "updated"
	if not rate:
		return "unchanged"
	frappe.get_doc(
		{"doctype": "Activity Cost", "employee": employee, "activity_type": activity_type, "costing_rate": rate}
	).insert(ignore_permissions=True)
	return "created"


def sync_employee(employee, activity_type=None, surcharge=None, on_date=None):
	"""Bring one employee's Activity Cost in line with the contract that applies today.

	Returns (outcome, reason): outcome is created, updated, unchanged, cleared or skipped.
	Without an applying contract (ended, cancelled, not started yet) the costing rate becomes 0, so
	no cost from an old or wrong contract lives on. A contract with no usable hours or amount is
	skipped and its Activity Cost left as it is.
	"""
	activity_type = activity_type or get_fallback_activity_type()
	if not activity_type:
		return "skipped", "no fallback activity type"
	if surcharge is None:
		surcharge = get_surcharge()
	contract = get_applying_contract(employee, on_date)
	if not contract:
		outcome = write_costing_rate(employee, activity_type, 0)
		return ("cleared" if outcome == "updated" else "unchanged"), None
	rate, reason = compute_costing_rate(contract, surcharge)
	if reason:
		return "skipped", reason
	return write_costing_rate(employee, activity_type, rate), None


def employees_with_contracts():
	"""Employees that ever had a submitted contract (cancelled ones included, so their cost is cleared)."""
	return frappe.get_all(
		"Employment Contract",
		filters={"docstatus": ("in", (1, 2))},
		pluck="employee",
		distinct=True,
		order_by="employee asc",
	)


def sync_all(on_date=None):
	"""Every employee with a contract. Returns the summary dict; holds no rates."""
	activity_type = get_fallback_activity_type()
	summary = {
		"activity_type": activity_type,
		"created": 0,
		"updated": 0,
		"unchanged": 0,
		"cleared": 0,
		"skipped": [],
	}
	if not activity_type:
		summary["error"] = _(
			"No enabled Fallback Activity Type is set in Phamos Settings → Timesheet Settings. No Activity Cost was changed."
		)
		return summary
	surcharge = get_surcharge()
	for employee in employees_with_contracts():
		frappe.db.savepoint(SAVEPOINT)
		try:
			outcome, reason = sync_employee(employee, activity_type, surcharge, on_date)
			frappe.db.release_savepoint(SAVEPOINT)
		except Exception:
			# One broken record must not stop everyone else: undo just this employee. The traceback
			# names the employee and the error, never a rate (it holds no local variables).
			frappe.db.rollback(save_point=SAVEPOINT)
			frappe.log_error(title=f"Activity Cost sync failed for {employee}")
			outcome, reason = "skipped", REASON_ERROR
		if outcome == "skipped":
			summary["skipped"].append(
				{
					"employee": employee,
					"employee_name": frappe.db.get_value("Employee", employee, "employee_name"),
					"reason": _(reason),
				}
			)
		else:
			summary[outcome] += 1
	return summary


@frappe.whitelist(methods=["POST"])
def update_activity_costs():
	"""Phamos Settings button: recalculate every employee's Activity Cost, switch on or off."""
	# Not frappe.only_for: it lets everyone through while tests run.
	if not set(MANAGER_ROLES) & set(frappe.get_roles()):
		frappe.throw(_("Only an HR Manager or System Manager can update Activity Costs."), frappe.PermissionError)
	return sync_all()


# Contract events and the daily job: only while the switch is on.


def on_contract_change(doc, method=None):
	"""Employment Contract on_submit / on_cancel / on_update_after_submit."""
	if not sync_is_on():
		return
	# A side effect: if it fails, the contract is still submitted or cancelled. The daily job and the
	# button try again.
	frappe.db.savepoint(SAVEPOINT)
	try:
		outcome, reason = sync_employee(doc.employee)
		frappe.db.release_savepoint(SAVEPOINT)
	except Exception:
		frappe.db.rollback(save_point=SAVEPOINT)
		frappe.log_error(title=f"Activity Cost sync failed for {doc.employee}")
		outcome, reason = "skipped", REASON_ERROR
	if outcome == "skipped":
		frappe.msgprint(
			_("Activity Cost for {0} was not updated: {1}.").format(doc.employee, _(reason)),
			indicator="orange",
			alert=True,
		)


def daily_sync():
	"""Scheduler: contracts start and end by date, so recalculate everyone once a day.

	Writes only where the rate changes. Skipped employees are not logged: the button shows them.
	"""
	if not sync_is_on():
		return
	sync_all()


# Privacy: ERPNext's whitelisted get_activity_cost reads Activity Cost without a permission check, so
# any Desk user could ask for any employee's costing rate. The Timesheet form calls it to prefill a
# row; the server computes the cost itself on save (Timesheet.update_cost), so users who may not read
# Activity Cost get 0 here and lose nothing.


@frappe.whitelist()
def get_activity_cost(employee=None, activity_type=None, currency=None, transaction_date=None):
	from erpnext.projects.doctype.timesheet.timesheet import get_activity_cost as erpnext_get_activity_cost

	# frappe.call drops transaction_date on ERPNext 15, which has no exchange rate by date here
	rate = frappe.call(erpnext_get_activity_cost, employee=employee, activity_type=activity_type, currency=currency,
		transaction_date=transaction_date)
	if rate and not frappe.has_permission("Activity Cost", "read"):
		rate = dict(rate)
		rate["costing_rate"] = 0
	return rate
