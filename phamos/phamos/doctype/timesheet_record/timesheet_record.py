# Copyright (c) 2023, Phamos GmbH and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import (cint, cstr, now_datetime, time_diff_in_seconds, get_datetime, flt, nowdate, get_first_day, get_last_day, get_url_to_form,)

from phamos.phamos.timesheet_utils import (
	compute_billable_hours,
	get_fallback_activity_type,
	is_enabled_activity_type,
	normalize_percent_billable,
	parse_percent,
)

class TimesheetRecord(Document):

	def validate(self):
		self.validate_ratings()
		self.validate_working_mode()

	def validate_working_mode(self):
		"""Only an enabled Working Mode can be picked (#2409). Checked only when it is set or changed, so a
		record that already has a mode that was disabled later still saves and submits."""
		if not self.working_mode or not (self.is_new() or self.has_value_changed("working_mode")):
			return
		if frappe.db.get_value("Working Mode", self.working_mode, "disabled"):
			frappe.throw(
				_("Working Mode {0} is disabled. Please pick another one.").format(self.working_mode),
				title=_("Working Mode"),
			)

	def set_fallback_activity_type(self, throw=False):
		"""Nobody is asked for an Activity Type (#2409): an empty or disabled one becomes the fallback from
		Phamos Settings. With `throw`, a missing or disabled fallback is an error naming where to fix it."""
		if is_enabled_activity_type(self.activity_type):
			return
		fallback = get_fallback_activity_type(throw=throw)
		if fallback:
			self.activity_type = fallback

	def validate_ratings(self):
		"""Value Add is the person's own rating; Percent Billable is what the customer is billed (#1031).
		Both are whole numbers from 0 to 100, typed or picked from the steps in Phamos Settings (#2407)."""
		value_add = 100 if cstr(self.value_add).strip() == "" else parse_percent(self.value_add)
		if value_add is None:
			frappe.throw(_("Value Add must be a whole number from 0 to 100 %."))
		self.value_add = value_add
		percent_billable = parse_percent(normalize_percent_billable(self.percent_billable))
		if percent_billable is None:
			frappe.throw(_("Percent Billable must be a whole number from 0 to 100 %."))
		self.percent_billable = percent_billable

	def before_insert(self):
		self.set_fallback_activity_type()
		self.check_implementation_time_limit_fully_used()

	def before_submit(self):
		if not self.to_time:
			frappe.throw(_("Cannot Submit, please mark record as complete"))
		if not self.working_mode:
			frappe.throw(_("Please pick a Working Mode to submit the timesheet record."))
		# Also lets old drafts with a since disabled Activity Type (e.g. "Execution") be submitted.
		self.set_fallback_activity_type(throw=True)

		# Frozen here, so changing the Phamos Settings switch later leaves this record as billed (#1746).
		self.billable_hours = self.compute_billable_hours()

		self.check_implementation_time_limit()

		try:
			if self.to_time:
				to_dt = get_datetime(self.to_time)
				creation_dt = get_datetime(self.creation)

				if to_dt.date() != creation_dt.date():
					self.timesheet_record_color = "Red"
				else:
					duration = (creation_dt - to_dt).total_seconds() / 3600
					if duration < 1:
						self.timesheet_record_color = "Green"
					else:
						self.timesheet_record_color = "Amber"
		except Exception as e:
			frappe.msgprint(f"Color coding failed: {e}")


	def on_submit(self):
		self.create_timesheet()
		self.sync_implementation_time_limit_summary()

	def on_cancel(self):
		self.delete_timesheet()
		self.sync_implementation_time_limit_summary()

	def compute_billable_hours(self):
		return compute_billable_hours(self.actual_time, self.percent_billable, self.value_add)

	def get_billable_hours(self):
		"""Stored Billable Hours once submitted; for a draft what submitting it now would store."""
		if self.docstatus == 1:
			return flt(self.billable_hours)
		return self.compute_billable_hours()

	def check_implementation_time_limit(self):
		implementation_name = self.get_implementation()
		if not implementation_name:
			return

		implementation = frappe.db.get_value(
			"Implementation",
			implementation_name,
			[
				"enable_time_limit",
				"recurring_monthly",
				"time_limit_from_date",
				"time_limit_to_date",
				"limit_hours",
				"enforce_limit",
				"warning_threshold_percent",
				"account_manager",
			],
			as_dict=True,
		)
		if not implementation or not implementation.enable_time_limit:
			return

		from_date, to_date = get_time_limit_period(implementation)
		if not from_date or not to_date:
			return

		limit_hours = flt(implementation.limit_hours)
		if not limit_hours:
			return

		used_hours = get_billable_hours_in_period_for_implementation(implementation_name, from_date, to_date)
		record_hours = self.get_billable_hours()
		total_hours = used_hours + record_hours

		percent = round(total_hours / limit_hours * 100, 1)
		remaining_hours_before = max(limit_hours - used_hours, 0)

		# A record without billable hours uses none of the limit, even when it is already overshot.
		if implementation.enforce_limit and record_hours > 0 and total_hours > limit_hours:
			is_account_manager = bool(implementation.account_manager) and frappe.session.user == implementation.account_manager

			if is_account_manager:
				frappe.msgprint(
					_(
						"Only {0}h were available out of the {1}h time limit for {2} to {3}, but this record "
						"takes total billable hours to {4}h. Submitting anyway since you are the account "
						"manager for this implementation."
					).format(round(remaining_hours_before, 2), limit_hours, from_date, to_date, round(total_hours, 2)),
					indicator="orange",
					alert=True,
				)
			else:
				frappe.throw(
					_(
						"Cannot submit: only {0}h are still available out of the {1}h time limit for {2} to "
						"{3}, and this record would exceed it. Only the account manager of this implementation "
						"can submit it."
					).format(
						round(remaining_hours_before, 2),
						limit_hours,
						from_date,
						to_date,
					)
				)

		if implementation.warning_threshold_percent:
			threshold_hours = limit_hours * flt(implementation.warning_threshold_percent) / 100
			if total_hours >= threshold_hours:
				frappe.msgprint(
					_(
						"Implementation {0} has now used {1}h of its {2}h time limit for {3} to {4} ({5}%)."
					).format(
						implementation_name,
						round(total_hours, 2),
						limit_hours,
						from_date,
						to_date,
						percent,
					),
					indicator="orange",
					alert=True,
				)
			# E-mail only for the record that crosses the threshold, not for every one after it.
			if used_hours < threshold_hours <= total_hours:
				notify_account_manager_of_time_limit(
					implementation_name,
					implementation.account_manager,
					_("Time limit warning: Implementation {0} at {1}%").format(implementation_name, percent),
					_(
						"Implementation {0} has now used {1}h of its {2}h time limit for {3} to {4} ({5}%)."
					).format(implementation_name, round(total_hours, 2), limit_hours, from_date, to_date, percent),
				)

	def check_implementation_time_limit_fully_used(self):
		implementation_name = self.get_implementation()
		if not implementation_name:
			return

		implementation = frappe.db.get_value(
			"Implementation",
			implementation_name,
			[
				"enable_time_limit",
				"recurring_monthly",
				"time_limit_from_date",
				"time_limit_to_date",
				"limit_hours",
				"enforce_limit",
				"account_manager",
			],
			as_dict=True,
		)
		if not implementation or not implementation.enable_time_limit or not implementation.enforce_limit:
			return
		# The account manager may book over the limit at submit, so they can still start a record.
		if implementation.account_manager and frappe.session.user == implementation.account_manager:
			return

		from_date, to_date = get_time_limit_period(implementation)
		if not from_date or not to_date:
			return

		limit_hours = flt(implementation.limit_hours)
		if not limit_hours:
			return

		used_hours = get_billable_hours_in_period_for_implementation(implementation_name, from_date, to_date)
		if used_hours >= limit_hours:
			frappe.throw(
				_(
					"Cannot create a new timesheet record: Implementation {0} has already used its full time "
					"limit of {1}h for the period {2} to {3}."
				).format(implementation_name, limit_hours, from_date, to_date)
			)

	def get_implementation(self):
		if not self.project:
			return None
		return frappe.db.get_value("Project", self.project, "custom_implementation")

	def sync_implementation_time_limit_summary(self):
		implementation_name = self.get_implementation()
		if implementation_name:
			update_implementation_time_limit_summary(implementation_name)

	def delete_timesheet(self):
		docstatus = frappe.db.get_value('Timesheet',self.timesheet,'docstatus')
		if docstatus == 0:
			frappe.db.set_value("Timesheet Record", self.name, "timesheet", '')
			frappe.delete_doc('Timesheet',self.timesheet)
			frappe.msgprint(_('Timesheet {0} deleted successfully').format(self.timesheet))
			self.reload()
		elif docstatus == 1:
			frappe.throw(_('The timesheet {0} linked to record {1} has already been submitted and cannot be canceled.').format(self.timesheet, self.name))

	def create_timesheet(self):
		description = "{0} : {1}".format(self.goal, self.result)
		actual_hours = round(float(self.actual_time) / 3600, 6)

		child_url = frappe.db.get_value("GitLab Issue", self.gitlab_issue, "issue_url") if self.gitlab_issue else None
		parent_url = frappe.db.get_value("GitLab Issue", self.gitlab_parent_issue, "issue_url") if self.gitlab_parent_issue else child_url

		timesheet = frappe.new_doc("Timesheet")
		timesheet.update(
			{
				"parent_project": self.project,
				"customer": self.customer,
				"note": description,
				"employee": self.employee,
				"custom_gitlab_child_issue_url": child_url,
				"custom_gitlab_parent_issue_url": parent_url,
			}
		)
		timesheet.append(
			"time_logs",
			{
				"is_billable": 1 if flt(self.billable_hours) > 0 else 0,
				"billing_hours": flt(self.billable_hours),
				"activity_type": self.activity_type,
				"custom_working_mode": self.working_mode,
				"from_time": self.from_time,
				"to_time": self.to_time,
				"expected_hours": round(float(self.expected_time) / 3600, 6),
				"hours": actual_hours,
				"description": description,
				"project": self.project,
				"task": self.task,
			},
		)
		timesheet.insert()
		self.db_set('timesheet', timesheet.name)

		# frappe.msgprint(_('Timesheet {0} Created').format(frappe.get_desk_link("Timesheet", timesheet.name)))

@frappe.whitelist()
def set_actual_time(from_time, to_time):
	if from_time and to_time:
		return time_diff_in_seconds(to_time, from_time)


TIME_LIMIT_NOTIFIED_MARK = "Time limit: account manager notified:"


def notify_account_manager_of_time_limit(implementation_name, account_manager, subject, message):
	if not account_manager:
		return
	account_manager_email = frappe.db.get_value("User", account_manager, "email") or account_manager
	try:
		frappe.sendmail(recipients=[account_manager_email], subject=subject, message=message)
	except Exception:
		frappe.log_error(frappe.get_traceback(), "Implementation time limit notification failed")


def get_enforced_time_limit_details(implementation_name):
	"""Returns implementation time-limit fields, or None if the limit doesn't apply/isn't enforced."""
	implementation = frappe.db.get_value(
		"Implementation",
		implementation_name,
		[
			"enable_time_limit",
			"recurring_monthly",
			"time_limit_from_date",
			"time_limit_to_date",
			"limit_hours",
			"enforce_limit",
			"account_manager",
		],
		as_dict=True,
	)
	if not implementation or not implementation.enable_time_limit or not implementation.enforce_limit:
		return None

	from_date, to_date = get_time_limit_period(implementation)
	if not from_date or not to_date:
		return None

	limit_hours = flt(implementation.limit_hours)
	if not limit_hours:
		return None

	implementation.from_date = from_date
	implementation.to_date = to_date
	implementation.limit_hours = limit_hours
	return implementation


def compute_time_limit_status(doc):
	"""Checks an in-memory Timesheet Record doc (already updated, not necessarily saved yet)
	against its implementation's time limit, without throwing. Used both by the whitelisted
	get_time_limit_status (desk form submit) and directly by other submit entry points (e.g.
	the Project Action Panel's Stop button) that build up the doc themselves before saving."""
	implementation_name = doc.get_implementation()
	if not implementation_name:
		return {"exceeds": False}

	details = get_enforced_time_limit_details(implementation_name)
	if not details:
		return {"exceeds": False}

	used_hours = get_billable_hours_in_period_for_implementation(
		implementation_name, details.from_date, details.to_date
	)
	requested_hours = doc.get_billable_hours()
	total_hours = used_hours + requested_hours
	remaining_hours = max(details.limit_hours - used_hours, 0)

	is_account_manager = bool(details.account_manager) and frappe.session.user == details.account_manager

	return {
		"exceeds": requested_hours > 0 and total_hours > details.limit_hours and not is_account_manager,
		"remaining_hours": remaining_hours,
		"requested_hours": requested_hours,
		"limit_hours": details.limit_hours,
		"from_date": details.from_date,
		"to_date": details.to_date,
	}


def check_record_access(doc, ptype):
	"""The employee's own record, or the given permission on it. The cockpit panels save and
	submit the employee's own records with ignore_permissions, so ownership has to count here too."""
	if doc.employee and frappe.db.get_value("Employee", doc.employee, "user_id") == frappe.session.user:
		return
	doc.check_permission(ptype)


def get_draft_over_limit(name, ptype):
	"""The draft record; throws unless the user may act on it and it really runs over the limit."""
	doc = frappe.get_doc("Timesheet Record", name)
	check_record_access(doc, ptype)
	if doc.docstatus != 0:
		frappe.throw(_("Only draft records can be handled here."))
	if not compute_time_limit_status(doc).get("exceeds"):
		frappe.throw(_("This record is not over any time limit; please submit it normally."))
	return doc


@frappe.whitelist()
def get_time_limit_status(name):
	"""Called from the client before submitting, to decide whether to show the
	cancel-and-notify-PM message instead of submitting straight away."""
	doc = frappe.get_doc("Timesheet Record", name)
	check_record_access(doc, "read")
	return compute_time_limit_status(doc)


@frappe.whitelist()
def notify_pm_of_time_limit(name):
	"""Emails the implementation's account manager with the hours the employee wants to submit,
	how many are actually available, and the to-time they logged, so the account manager has an
	idea before deciding whether to submit it themselves."""
	doc = get_draft_over_limit(name, "write")
	implementation_name = doc.get_implementation()
	details = get_enforced_time_limit_details(implementation_name)

	if not details.account_manager:
		frappe.throw(_("No account manager is set on this implementation to notify."))
	if frappe.db.exists(
		"Comment",
		{
			"reference_doctype": "Timesheet Record",
			"reference_name": doc.name,
			"comment_type": "Info",
			"content": ["like", f"{TIME_LIMIT_NOTIFIED_MARK}%"],
		},
	):
		frappe.throw(_("The account manager has already been notified about this record."))

	used_hours = get_billable_hours_in_period_for_implementation(
		implementation_name, details.from_date, details.to_date
	)
	remaining_hours = max(details.limit_hours - used_hours, 0)
	requested_hours = doc.get_billable_hours()
	record_url = get_url_to_form("Timesheet Record", doc.name)

	notify_account_manager_of_time_limit(
		implementation_name,
		details.account_manager,
		_("Approval needed: {0}h timesheet submission for {1}").format(round(requested_hours, 2), doc.project),
		_(
			"{0} wants to submit {1}h billable for Project {2} (to time: {3}), but only {4}h are still "
			"available out of the {5}h time limit for {6} to {7}. Only you, as the account manager, can "
			"submit this record as requested.<br><br>"
			"<a href=\"{8}\">Open Timesheet Record {9}</a>"
		).format(
			doc.employee or frappe.session.user,
			round(requested_hours, 2),
			doc.project,
			doc.to_time,
			round(remaining_hours, 2),
			details.limit_hours,
			details.from_date,
			details.to_date,
			record_url,
			doc.name,
		),
	)

	# Marks the record, so the account manager sees it in the timeline and it is sent only once.
	doc.add_comment("Info", f"{TIME_LIMIT_NOTIFIED_MARK} {details.account_manager}")
	return {"remaining_hours": remaining_hours, "requested_hours": requested_hours}


@frappe.whitelist()
def submit_at_available_hours(name):
	"""Keeps the employee's logged from/to time exactly as entered, and only lowers Percent Billable
	to the largest whole percentage (not the largest step, #2407) whose billable hours still fit what
	is available under the implementation's time limit."""
	doc = get_draft_over_limit(name, "submit")
	implementation_name = doc.get_implementation()
	details = get_enforced_time_limit_details(implementation_name)

	actual_hours = flt(doc.actual_time) / 3600
	if not actual_hours:
		frappe.throw(_("Cannot adjust hours: no actual time is logged on this record."))

	used_hours = get_billable_hours_in_period_for_implementation(
		implementation_name, details.from_date, details.to_date
	)
	original_percent_billable = doc.percent_billable

	fitting_percent_billable = largest_percent_billable_that_fits(
		doc.actual_time, doc.value_add, used_hours, details.limit_hours
	)
	# Only ever lower the billable share, never raise it above what was logged.
	new_percent_billable = min(cint(original_percent_billable), fitting_percent_billable)

	doc.percent_billable = new_percent_billable
	# Access was checked above; the panels submit the employee's own records the same way.
	doc.flags.ignore_permissions = True
	doc.save()
	doc.submit()

	doc.add_comment(
		"Info",
		_(
			"Percent billable reduced from {0}% to {1}% to fit the {2}h time limit for {3} to {4}. "
			"From/To Time were kept exactly as logged."
		).format(
			original_percent_billable,
			new_percent_billable,
			details.limit_hours,
			details.from_date,
			details.to_date,
		),
	)
	return {"percent_billable": doc.percent_billable}


def largest_percent_billable_that_fits(actual_time, value_add, used_hours, limit_hours):
	"""The largest whole Percent Billable from 0 to 100 that keeps the period within its limit.

	Same formula as the stored Billable Hours, so Value Add counts when the switch is on (#1746), and
	the same comparison as check_implementation_time_limit, so the record it returns always submits."""
	for percent in range(100, -1, -1):
		if flt(used_hours) + compute_billable_hours(actual_time, percent, value_add) <= flt(limit_hours):
			return percent
	return 0


def get_time_limit_period(implementation):
	"""Returns (from_date, to_date) for the implementation's current time-limit period.

	If the implementation repeats every calendar month, the period is always
	today's month, computed on the fly. Otherwise it is the fixed date range
	set on the implementation (e.g. for a one-off trial phase).
	"""
	if implementation.recurring_monthly:
		today = nowdate()
		return get_first_day(today), get_last_day(today)
	return implementation.time_limit_from_date, implementation.time_limit_to_date


def get_billable_hours_in_period_for_implementation(implementation_name, from_date, to_date):
	projects = frappe.get_all(
		"Project", filters={"custom_implementation": implementation_name}, pluck="name"
	)
	if not projects:
		return 0.0

	rows = frappe.get_all(
		"Timesheet Record",
		filters={
			"project": ["in", projects],
			"docstatus": 1,
			"from_time": ["between", [f"{from_date} 00:00:00", f"{to_date} 23:59:59"]],
		},
		fields=["billable_hours"],
	)
	# Submitted records only, so the stored Billable Hours are always set (#1746).
	return sum(flt(row.billable_hours) for row in rows)


def update_implementation_time_limit_summary(implementation_name):
	implementation = frappe.db.get_value(
		"Implementation",
		implementation_name,
		[
			"enable_time_limit",
			"recurring_monthly",
			"time_limit_from_date",
			"time_limit_to_date",
			"limit_hours",
		],
		as_dict=True,
	)
	if not implementation:
		return None

	# update_modified=False: this also runs in Implementation.on_update, and a new modified
	# timestamp there makes the next save of the open form fail as "modified after you opened it".
	if not implementation.enable_time_limit:
		values = {"hours_used_this_period": 0, "remaining_hours": 0, "time_limit_percent_used": 0}
		frappe.db.set_value("Implementation", implementation_name, values, update_modified=False)
		return values

	from_date, to_date = get_time_limit_period(implementation)
	if not from_date or not to_date:
		return None

	used_hours = get_billable_hours_in_period_for_implementation(implementation_name, from_date, to_date)
	limit_hours = flt(implementation.limit_hours)
	remaining_hours = (limit_hours - used_hours) if limit_hours else 0.0
	percent_used = (used_hours / limit_hours * 100) if limit_hours else 0.0

	values = {
		"hours_used_this_period": used_hours,
		"remaining_hours": remaining_hours,
		"time_limit_percent_used": percent_used,
	}
	frappe.db.set_value("Implementation", implementation_name, values, update_modified=False)
	return values


def refresh_monthly_time_limit_summaries():
	"""Daily: a new month starts a new period, so the stored summary must not keep last month's hours."""
	for name in frappe.get_all(
		"Implementation", filters={"enable_time_limit": 1, "recurring_monthly": 1}, pluck="name"
	):
		update_implementation_time_limit_summary(name)


def sync_implementation_time_limit_summary_on_save(doc, method=None):
	values = update_implementation_time_limit_summary(doc.name)
	if values:
		# so the saved form shows the fresh summary without a reload
		doc.update(values)
