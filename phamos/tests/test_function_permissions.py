# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Website accounts get no data and change nothing through these functions, staff still can (#2522, part 3)."""

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

WEBSITE = "checks-website@example.com"
STAFF = "checks-staff@example.com"  # no role that opens the records below
MANAGER = "checks-manager@example.com"  # may read and change them
ACCOUNTANT = "checks-accountant@example.com"  # may create a Purchase Invoice
MANAGER_ROLES = ("System Manager", "Sales Manager", "Sales User", "Sales Master Manager", "Employee")

IMPLEMENTATION = "phamos.phamos.doctype.implementation.implementation"
CHAPTER = "phamos.phamos.doctype.implementation_chapter.implementation_chapter"
MIS = "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary"
IMPORT = "phamos.phamos.doctype.lead_data_import.lead_data_import"
REENRICH = "phamos.phamos.doctype.lead_data_import.services.reenrichment"
RECORD = "phamos.phamos.doctype.timesheet_record.timesheet_record"
BIRTHDAY = "phamos.phamos.doctype.birthday_wish.birthday_wish"
ACTION = "phamos.phamos.doctype.incident_corrective_action.incident_corrective_action"
SCHEDULE = "phamos.phamos.doctype.team_daily_schedule.team_daily_schedule"
CAPACITY = "phamos.phamos.page.team_capacity_overview.team_capacity_overview"
GROUPS = "phamos.gitlab_integration.gitlab_group_utils"
DASHBOARD = "phamos.gitlab_integration.page.gitlab_issue_dashboard.gitlab_issue_dashboard"
OKR = "phamos.okr_addon.doctype.okr.okr"
OKR_DASHBOARD = "phamos.okr_addon.page.okr_dashboard.okr_dashboard"
RAVEN = "phamos.custom_scripts.custom_python.raven_daily_thread"
RECEIPT = "phamos.phamos.doctype.accounting_receipt"
MATTERMOST = "phamos.custom_scripts.custom_python.mattermost_daily_thread"
COCKPIT = "phamos.api.personal_cockpit"
PROPOSALS = "phamos.mailcow_integration.hybrid_meeting.create_proposals_and_send_email"

STAFF_ROLE_DOCTYPES = (
	"Escalation",
	"Escalation Reason",
	"Incident Corrective Action",
	"Risk Mitigation Response",
	"Risk Register Entry",
)
DATES = {"from_date": "2026-01-01", "to_date": "2026-01-31"}
SEARCH = {"doctype": "", "txt": "", "searchfield": "name", "start": 0, "page_len": 5}

# Every staff account may call these.
FOR_STAFF = {
	f"{IMPLEMENTATION.replace('implementation.implementation', 'escalation.escalation')}.get_status_before_date": {
		"implementation": "Checks Implementation", "open_date": "2026-01-01"},
	f"{BIRTHDAY}.get_pending_birthday_wish_prompts": {},
	f"{SCHEDULE}.email_account_with_dav_password_query": {**SEARCH, "filters": {}},
	f"{CAPACITY}.get_team_capacity": {"filters": json.dumps(DATES)},
	f"{CAPACITY}.get_all_teams": {},
	f"{DASHBOARD}.get_gitlab_issue_dashboard_data": DATES,
	f"{DASHBOARD}.get_gitlab_issue_drilldown": DATES,
	f"{DASHBOARD}.get_lifetime_ticket_drilldown": {"year": 2026, "month": 1},
	f"{COCKPIT}.search_timer_projects": {},
}


class Reached(Exception):
	pass


def _user(email, roles):
	if frappe.db.exists("User", email):
		return
	frappe.get_doc({"doctype": "User", "email": email, "first_name": "Checks", "send_welcome_email": 0,
		"roles": [{"role": role} for role in roles]}).insert(ignore_permissions=True)


def _record(doctype, name, **values):
	"""Written without validation: the tests need a record to ask for, not a complete one."""
	doc = frappe.get_doc({"doctype": doctype, **values})
	doc.name = name
	doc.set_user_and_timestamp()
	doc.db_insert(ignore_if_duplicate=True)


class TestFunctionPermissions(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		_user(WEBSITE, [])
		_user(STAFF, ["Projects User"])
		_user(MANAGER, MANAGER_ROLES)
		_user(ACCOUNTANT, ["Accounts User"])
		_record("Customer", "Checks Customer", customer_name="Checks Customer")
		_record("Implementation", "Checks Implementation", customer="Checks Customer", status="Active",
			user_with_permission=MANAGER)
		_record("Implementation Chapter", "Checks Chapter", implementation="Checks Implementation", status="Draft")
		_record("Lead", "Checks Lead", lead_name="Checks Lead", status="Lead")
		_record("Lead Data Import", "Checks Import", input_type="URL", source_url="https://example.com")
		_record("Monthly Implementation Summary", "Checks MIS", implementation="Checks Implementation", year=2026)
		_record("OKR", "Checks OKR", title="Checks OKR", target_date=add_days(today(), 30))
		_record("Birthday Wish", "Checks Wish", status="Collecting")
		_record("Timesheet Record", "Checks Record", goal="Checks")
		_record("Incident Corrective Action", "Checks Action", implementation="Checks Implementation")

	def setUp(self):
		self.addCleanup(frappe.set_user, "Administrator")
		# Some functions commit; the records above must go with the rollback at the end of the class.
		patcher = patch.object(frappe.db, "commit")
		patcher.start()
		self.addCleanup(patcher.stop)
		frappe.db.savepoint("checks")
		self.addCleanup(frappe.db.rollback, save_point="checks")

	def assert_refused(self, user, method, **kwargs):
		frappe.set_user(user)
		with self.subTest(user=user, method=method), self.assertRaises(frappe.PermissionError):
			frappe.call(method, **kwargs)

	def assert_answers(self, user, method, **kwargs):
		frappe.set_user(user)
		with self.subTest(user=user, method=method):
			return frappe.call(method, **kwargs)

	def check(self, method, inner=None, **kwargs):
		"""Refused without the permission, answered with it. With `inner`, a function behind the check, the
		call stops there: it would reach another system or needs a complete record."""
		for user in (WEBSITE, STAFF):
			self.assert_refused(user, method, **kwargs)
		if not inner:
			return self.assert_answers(MANAGER, method, **kwargs)
		frappe.set_user(MANAGER)
		with self.subTest(method=method, inner=inner), patch(inner, side_effect=Reached) as work:
			try:
				frappe.call(method, **kwargs)
			except Exception:
				pass  # Reached, or what the function makes of it
			work.assert_called()

	def test_staff_functions(self):
		for method, kwargs in FOR_STAFF.items():
			self.assert_refused(WEBSITE, method, **kwargs)
			self.assert_answers(STAFF, method, **kwargs)

	def test_escalation_and_risk_records_are_for_staff(self):
		for doctype in STAFF_ROLE_DOCTYPES:
			rights = {row.role: row for row in frappe.get_meta(doctype).permissions}
			with self.subTest(doctype=doctype):
				self.assertNotIn("All", rights)
				for right in ("read", "write", "create"):
					self.assertFalse(frappe.has_permission(doctype, right, user=WEBSITE))
					self.assertTrue(frappe.has_permission(doctype, right, user=STAFF))
				if frappe.get_meta(doctype).is_submittable:
					self.assertTrue(frappe.has_permission(doctype, "submit", user=STAFF))

	def test_staff_account_saves_an_escalation_reason(self):
		frappe.set_user(STAFF)
		doc = frappe.get_doc({"doctype": "Escalation Reason"})
		for field in doc.meta.get("fields", {"reqd": 1}):
			doc.set(field.fieldname, "Checks")
		doc.insert()
		self.assertTrue(doc.name)
		frappe.set_user(WEBSITE)
		self.assertRaises(frappe.PermissionError, doc.save)

	def test_sharing_an_incident(self):
		self.assert_refused(WEBSITE, f"{ACTION}.share_with_internal_team", name="Checks Action")
		self.assertEqual(self.assert_answers(STAFF, f"{ACTION}.share_with_internal_team", name="Checks Action"), [])

	def test_implementation_reading(self):
		name = {"name": "Checks Implementation"}
		implementation = {"implementation": "Checks Implementation"}
		self.check(f"{IMPLEMENTATION}.get_financial_history", customer="Checks Customer", **name)
		self.check(f"{IMPLEMENTATION}.get_financial_snapshot", customer="Checks Customer", **name)
		self.check(f"{IMPLEMENTATION}.sync_modules_with_implementation_chapters", **name)
		self.check(f"{IMPLEMENTATION}.recompute_implementation_stats", **name)
		self.check(f"{IMPLEMENTATION}.get_implementation_rank_overview", **name)
		self.check(f"{IMPLEMENTATION}.are_all_projects_closed", implementation_name="Checks Implementation")
		self.check(f"{IMPLEMENTATION}.get_auto_email_reports", user_email=MANAGER)
		self.check(f"{IMPLEMENTATION}.get_auto_email_reports_for_users", user_list=[MANAGER])
		for method in ("get_gitlab_projects_count", "get_gitlab_issues_count", "get_gitlab_milestones_count"):
			self.check(f"{IMPLEMENTATION}.{method}", **implementation)

	def test_form_of_a_new_record(self):
		"""The form asks before the first save, with a name that does not exist yet."""
		self.check(f"{IMPLEMENTATION}.get_financial_snapshot", name="new-implementation-1")
		self.check(f"{IMPLEMENTATION}.get_gitlab_projects_count", implementation="new-implementation-1")
		self.assertEqual(self.assert_answers(MANAGER, f"{OKR}.get_child_kra_progress", okr_name="new-okr-1"), [])

	def test_implementation_changes(self):
		self.check(f"{IMPLEMENTATION}.recompute_all_implementation_stats", f"{IMPLEMENTATION}.frappe.get_all")
		self.check(f"{IMPLEMENTATION}.generate_auto_email_reports", docname="Checks Implementation")
		self.check(f"{IMPLEMENTATION}.escalate_implementation", f"{IMPLEMENTATION}._get_escalation_snapshot",
			implementation_name="Checks Implementation", reason="Checks")
		with patch(f"{CHAPTER}.REQUIRED_TO_PLAN", ()):
			self.check(f"{CHAPTER}.set_as_planned", f"{CHAPTER}.create_revision_snapshot", name="Checks Chapter")

	def test_monthly_summary(self):
		project = {"docname": "Checks MIS", "project": "Checks Project"}
		hours = f"{MIS}._project_remaining_hours"
		self.check(f"{MIS}.get_dn_allocation_project_summary", docname="Checks MIS")
		self.check(f"{MIS}.get_dn_allocation_preview", hours, **project)
		self.check(f"{MIS}.create_dns_from_allocations", hours, allocations="[]", **project)
		self.check(f"{MIS}.save_timesheet_billable_in_mis", docname="Checks MIS", rows="[]")

	def test_reading_a_summary_is_not_enough_to_change_hours(self):
		frappe.share.add("Monthly Implementation Summary", "Checks MIS", STAFF, read=1, flags={"ignore_share_permission": True})
		self.assert_answers(STAFF, f"{MIS}.get_dn_allocation_project_summary", docname="Checks MIS")
		self.assert_refused(STAFF, f"{MIS}.save_timesheet_billable_in_mis", docname="Checks MIS", rows="[]")
		self.assert_refused(STAFF, f"{MIS}.create_dns_from_allocations", docname="Checks MIS", project="X", allocations="[]")

	def test_lead_data_import(self):
		name = {"lead_data_import_name": "Checks Import"}
		self.check(f"{IMPORT}.extract_leads", f"{IMPORT}.frappe.enqueue", **name)
		self.check(f"{IMPORT}.preview_screenshot_leads",
			"phamos.phamos.doctype.lead_data_import.pipelines.screenshot.preview", **name)
		self.check(f"{IMPORT}.create_leads_from_preview",
			"phamos.phamos.doctype.lead_data_import.pipelines.screenshot.create_from_preview", leads_json="[]", **name)
		for module in (IMPORT, REENRICH):
			self.check(f"{module}.re_enrich_incomplete", f"{REENRICH}._re_enrich_import_rows", **name)

	def test_mail_with_an_attachment_still_starts_the_extraction(self):
		"""Runs for whoever fetches or saves the mail, without a right on the import."""
		from phamos.phamos.doctype.lead_data_import import lead_data_import

		frappe.get_doc({"doctype": "File", "file_name": "card.pdf", "file_url": "https://example.com/card.pdf",
			"attached_to_doctype": "Lead Data Import", "attached_to_name": "Checks Import"}).insert(ignore_permissions=True)
		frappe.set_user(STAFF)
		with patch.object(lead_data_import.frappe, "enqueue") as enqueue:
			self.assertTrue(lead_data_import.sync_email_attachment_and_extract("Checks Import"))
		enqueue.assert_called_once()

	def test_lifetime_tickets(self):
		"""On version-15 these two ask for the right on GitLab Issue, as before."""
		self.check(f"{DASHBOARD}.get_lifetime_tickets", **DATES)
		self.check(f"{DASHBOARD}.get_lifetime_label_options")

	def test_gitlab_groups_and_projects(self):
		self.check(f"{GROUPS}.create_gitlab_group_for_customer", f"{GROUPS}.create_gitlab_group",
			customer_name="Checks Customer")
		_record("GitLab Group", "Checks Group", title="Checks Group", group_id="1", customer="Checks Customer")
		self.check(f"{GROUPS}.create_gitlab_project_for_implementation", f"{GROUPS}.create_gitlab_project",
			implementation_name="Checks Implementation")

	def test_gitlab_counts_of_a_customer(self):
		_record("GitLab Group", "Checks Group", customer="Checks Customer")
		_record("GitLab Project", "Checks GitLab Project", group="Checks Group")
		_record("GitLab Issue", "Checks GitLab Issue", gitlab_project="Checks GitLab Project")
		for method in ("get_gitlab_group_count", "get_gitlab_project_count", "get_gitlab_issue_count"):
			self.assertEqual(self.check(f"phamos.api.{method}", customer="Checks Customer"), 1)

	def test_receipt_from_an_issue(self):
		"""Needs write permission on the Issue: it gets the link, and its files move to the receipt."""
		method = f"{RECEIPT}.accounting_receipt.make_accounting_receipt"
		_record("Issue", "Checks Issue", subject="Checks Issue")
		frappe.share.add("Issue", "Checks Issue", MANAGER, read=1, notify=0)
		for user in (WEBSITE, STAFF, MANAGER):
			self.assert_refused(user, method, issue="Checks Issue")
		frappe.set_user("Administrator")
		frappe.share.add("Issue", "Checks Issue", MANAGER, read=1, write=1, notify=0)
		# The link field was added to Issue in the Desk, a new site lacks it.
		with patch.object(type(frappe.get_doc("Issue", "Checks Issue")), "db_set") as link:
			receipt = self.assert_answers(MANAGER, method, issue="Checks Issue")
		link.assert_called_once_with("accounting_receipt", receipt)

	def test_invoice_from_a_receipt(self):
		"""Needs write permission on the receipt and the right to create a Purchase Invoice."""
		_record("Accounting Receipt", "Checks Receipt", title="Checks Receipt")
		receipt = frappe.get_doc("Accounting Receipt", "Checks Receipt")
		frappe.share.add("Accounting Receipt", "Checks Receipt", ACCOUNTANT, read=1, notify=0)
		insert = "erpnext.accounts.doctype.purchase_invoice.purchase_invoice.PurchaseInvoice.insert"
		with patch(insert, side_effect=Reached), patch(
			"erpnext.accounts.doctype.purchase_invoice.purchase_invoice.PurchaseInvoice.set_missing_values"
		):
			# MANAGER may write the receipt, but not create the invoice
			for user in (WEBSITE, STAFF, ACCOUNTANT, MANAGER):
				frappe.set_user(user)
				with self.subTest(user=user), self.assertRaises(frappe.PermissionError):
					receipt.make_purchase_invoice()
			frappe.set_user("Administrator")
			frappe.share.add("Accounting Receipt", "Checks Receipt", ACCOUNTANT, read=1, write=1, notify=0)
			frappe.set_user(ACCOUNTANT)
			self.assertRaises(Reached, receipt.make_purchase_invoice)

	def test_receipt_fields_for_the_extraction(self):
		self.assertTrue(self.check(f"{RECEIPT}.data_extract.get_accounting_receipt_extraction_meta")["fields"])

	def test_okr(self):
		for method in ("get_measurable_summary_static", "get_child_kra_progress", "recalculate_measurable_progress"):
			self.check(f"{OKR}.{method}", okr_name="Checks OKR")
		for method in ("ensure_parent_is_group", "get_krs_from_parent_okr", "get_okr_type_options"):
			self.check(f"{OKR}.{method}", parent_okr="Checks OKR")
		self.check(f"{OKR}.parent_kra_link_query", filters={"parent_okr": "Checks OKR"}, **SEARCH)
		for method in ("get_dashboard_data", "export_dashboard_data", "get_dashboard_template"):
			self.check(f"{OKR_DASHBOARD}.{method}")

	def test_chat_posts(self):
		self.check(f"{RAVEN}.create_raven_thread", f"{RAVEN}._validate_raven_installed")
		self.check(f"{RAVEN}.test_raven_thread", f"{RAVEN}._validate_raven_installed")
		self.check(f"{MATTERMOST}.create_mattermost_thread", f"{MATTERMOST}.get_thought_of_the_day")
		self.check(f"{BIRTHDAY}.test_post_birthday_wish_to_raven", f"{RAVEN}._validate_raven_installed",
			birthday_wish="Checks Wish")

	def test_time_limit_of_a_record(self):
		self.check(f"{RECORD}.get_time_limit_status", f"{RECORD}.compute_time_limit_status", name="Checks Record")
		self.check(f"{RECORD}.notify_pm_of_time_limit", f"{RECORD}.compute_time_limit_status",
			name="Checks Record")

		# The employee's own record, without a right on the DocType: the action panels do this.
		frappe.set_user("Administrator")
		_record("Employee", "Checks Employee", employee_name="Checks", user_id=STAFF, status="Active")
		frappe.db.set_value("Timesheet Record", "Checks Record", "employee", "Checks Employee")
		with patch(f"{RECORD}.compute_time_limit_status", return_value={"exceeds": False}):
			self.assertEqual(
				self.assert_answers(STAFF, f"{RECORD}.get_time_limit_status", name="Checks Record"), {"exceeds": False}
			)

	def test_proposals_with_a_file_of_someone_else(self):
		file = frappe.get_doc({"doctype": "File", "file_name": "checks.txt", "content": "checks", "is_private": 1}).insert()
		payload = {"recipients": STAFF, "proposals": [{"start": "2027-02-01 10:00:00", "end": "2027-02-01 11:00:00"}]}
		with patch("phamos.mailcow_integration.hybrid_meeting._sogo_put", side_effect=ZeroDivisionError) as put:
			self.assert_refused(WEBSITE, PROPOSALS, payload=json.dumps(payload))
			self.assert_refused(STAFF, PROPOSALS, payload=json.dumps({**payload, "attachments": [file.name]}))
			put.assert_not_called()
			# without the file it gets as far as the calendar
			with self.assertRaises(ZeroDivisionError):
				frappe.call(PROPOSALS, payload=json.dumps(payload))

	def test_timer_project(self):
		project = frappe.db.get_value("Project", {}) or "Checks Project"
		self.assert_refused(WEBSITE, f"{COCKPIT}.get_timer_project_info", project=project)
		with patch("phamos.api.personal_timer.get_timer_project_info", return_value={"ok": 1}):
			self.assertEqual(self.assert_answers(STAFF, f"{COCKPIT}.get_timer_project_info", project=project), {"ok": 1})
