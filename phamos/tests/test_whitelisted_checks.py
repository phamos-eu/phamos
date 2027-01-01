# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Every whitelisted function checks who calls it, or is listed here with the reason why not (#2522).

Any logged-in account can call a whitelisted function, website accounts included. This test reads the
source only. It follows calls a few steps to a known check, so it finds a forgotten check, not a wrong one.

It fails for your new function? Add a check (`doc.check_permission`, `frappe.has_permission`, or
`phamos.access.only_for_desk_users`). Only if it needs none, add it to NO_CHECK under the fitting reason.
"""

import ast
import unittest
from functools import lru_cache
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
MAX_STEPS = 3
CHECKS = {
	"check_permission",
	"has_permission",
	"get_list",  # applies the user's permissions
	"only_for",
	"only_for_desk_users",
	"_require_access",
	"_require_employee",
	"_require_map_editor",
	"_require_user",
}

NO_CHECK = {
	"for visitors without a login": """
		configurator/submit.py: confirm_followups
		configurator/web.py: get_followup save_followup choose_next continue_followup pause_followup opt_out
		gitlab_integration/gitlab_utils.py: gitlab_webhook_receiver
		api/ophice_guest.py: guest_info start_check guest_leave
		mailcow_integration/hybrid_meeting.py: confirm_proposal
		marketing/web.py: order_tickets hold interest subscribe ics reminders
		web_profile/docs_search.py: suggest
		www/scan.py: get_context_for_dev
		www/schedule_interview/index.py: schedule_interview get_available_slots
	""",
	"only the caller's own data, or a save that checks the permission": """
		api/__init__.py: get_sales_order_kpi_preference set_sales_order_kpi_preference
		api/ophice.py: cockpit_heartbeat
		api/personal_cockpit.py: has_chat get_active_focus get_focus_options get_focus_history focus_switch
			focus_park end_focus get_challenges suggest_challenge create_challenge get_day_state remove_from_day
			move_in_day start_day get_timer_state get_timeline get_my_checkins get_my_contracts get_my_leave
			get_my_leave_balance get_leave_form_options get_my_receipts get_ideas get_idea_options
		api/timesheet_timer.py: get_active_project_session start_project_timer create_break_timesheet
		events/event_calendar.py: get_events
		events/job_applicant.py: invite_for_interview
		events/project.py: make_timesheet
		mailcow_integration/availability/create_event.py: create_sogo_event
		mailcow_integration/availability/next_free_slot.py: free_slots_for_day next_three_free_slots_me
		mailcow_integration/caldav/sync_event.py: pull_event_slots
		phamos/doctype/birthday_wish/birthday_wish.py: save_birthday_wish_message mute_birthday_wish
		phamos/doctype/have_a_great_day/have_a_great_day.py: create_todays_feedback mute_daily_dialog
		phamos/doctype/timesheet_record/timesheet_record.py: submit_at_available_hours
		phamos/page/dev_action_panel/dev_action_panel.py: get_active_session get_my_designation start_issue_timer
			get_time_stats create_break_timesheet get_dev_my_projects get_project_timesheets assign_dev_project
			get_active_project_session start_project_timer get_current_employee get_my_timesheets
		phamos/page/project_action_panel/project_action_panel.py: create_timesheet_record update_to_time
			close_open_row_and_add_break get_assigned_projects create_and_submit_timesheet
			get_timesheet_records_by_date update_and_submit_timesheet_record check_draft_timesheet_record
			fetch_projects get_project_count total_hours_worked_today total_hours_worked_in_this_week
			total_hours_worked_in_this_month self_assign_project
		phriend/api.py: get_test_target
	""",
	"settings, labels, counts or a calculation, no records": """
		api/__init__.py: get_gitlab_group_count get_gitlab_project_count get_gitlab_issue_count get_popup_doctypes
		api/human_resources_spa.py: get_privacy_settings
		phamos/doctype/have_a_great_day/have_a_great_day.py: get_user_time
		phamos/doctype/implementation/implementation.py: graphical_representation
		phamos/doctype/timesheet_record/timesheet_record.py: set_actual_time
		phamos/page/dev_action_panel/dev_action_panel.py: get_gitlab_labels
		phamos/page/project_action_panel/project_action_panel.py: get_project_count_all set_actual_time
		phriend/api.py: get_testing_on_production
	""",
	"open: only on version-15, to be decided in #2522": """
		phamos/doctype/accounting_receipt/accounting_receipt.py: make_accounting_receipt make_purchase_invoice
		phamos/doctype/accounting_receipt/data_extract.py: get_accounting_receipt_extraction_meta
	""",
	"cannot run: replaced by a later function of the same name, or its DocType was never added": """
		phamos/page/extract_pdf/extract_pdf.py: party_rules save_party_rules
		phamos/page/project_action_panel/project_action_panel.py: is_task_running
	""",
}
# The check of these comes with other work.
ELSEWHERE = {
	"phamos/page/implementation_dashb/implementation_dashb.py",  # #2291
}
# Moves to its own app (#2517).
SKIPPED_FOLDERS = {"bookstack_integration", "node_modules"}


def allowed():
	out = set()
	for text in NO_CHECK.values():
		path = None
		for word in text.split():
			if word.endswith(":"):
				path = word[:-1]
			else:
				out.add(f"{path}: {word}")
	return out


def _imports(node, package):
	"""{local name: (module, name in it or None)} of the imports inside `node`."""
	out = {}
	for item in ast.walk(node):
		if isinstance(item, ast.ImportFrom):
			base = package[: len(package) - item.level + 1] if item.level else []
			module = ".".join([*base, *(item.module.split(".") if item.module else [])])
			out.update({alias.asname or alias.name: (module, alias.name) for alias in item.names})
		elif isinstance(item, ast.Import):
			out.update({alias.asname: (alias.name, None) for alias in item.names if alias.asname})
	return out


def _package(path):
	return list(path.relative_to(APP.parent).parent.parts)


@lru_cache(maxsize=None)
def _module(path):
	tree = ast.parse(path.read_text(encoding="utf-8"))
	functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
	return tree, functions, _imports(tree, _package(path))


def _function(module, name):
	"""(path, node) of a function of this app, None for anything else."""
	base = APP.parent.joinpath(*module.split("."))
	for path in (base.with_suffix(".py"), base / "__init__.py"):
		if path.is_file() and APP in path.parents:
			node = _module(path)[1].get(name)
			return (path, node) if node else None


def _name(func):
	return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _target(path, caller, func):
	"""The function of this app that `func` names, as seen from `caller` in `path`."""
	_tree, functions, imports = _module(path)
	imports = {**imports, **_imports(caller, _package(path))}
	if isinstance(func, ast.Name):
		if func.id in functions:
			return path, functions[func.id]
		module, name = imports.get(func.id, (None, None))
		return _function(module, name) if module and name else None
	if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in imports:
		module, name = imports[func.value.id]
		return _function(f"{module}.{name}" if name else module, func.attr)


def is_checked(path, node, steps=MAX_STEPS):
	"""Whether the function, or one it calls within `steps`, names a known check or a PermissionError."""
	functions = [item.func for item in ast.walk(node) if isinstance(item, ast.Call)]
	functions += [item for item in node.decorator_list if not isinstance(item, ast.Call)]
	if any(_name(func) in CHECKS for func in functions):
		return True
	if any(isinstance(item, ast.Attribute) and item.attr == "PermissionError" for item in ast.walk(node)):
		return True
	if not steps:
		return False
	targets = (_target(path, node, func) for func in functions)
	return any(is_checked(*target, steps - 1) for target in targets if target and target[1] is not node)


def unchecked():
	out = set()
	for path in sorted(APP.rglob("*.py")):
		short = path.relative_to(APP)
		if SKIPPED_FOLDERS & set(short.parts) or str(short) in ELSEWHERE:
			continue
		for node in ast.walk(_module(path)[0]):
			if (
				isinstance(node, ast.FunctionDef)
				and any("whitelist" in ast.unparse(item) for item in node.decorator_list)
				and not is_checked(path, node)
			):
				out.add(f"{short}: {node.name}")
	return out


class TestWhitelistedChecks(unittest.TestCase):
	def test_every_function_checks_who_calls_it(self):
		self.assertEqual(
			sorted(unchecked() - allowed()), [], "No visible permission check, see the top of this test file"
		)

	def test_a_missing_check_is_noticed(self):
		"""Guards the test itself: a function without a check is found, one with a check is not."""
		source = "def open():\n\treturn frappe.get_all('Lead')\n\ndef closed():\n\tfrappe.has_permission('Lead')\n"
		unguarded, guarded = ast.parse(source).body
		self.assertFalse(is_checked(Path(__file__).resolve(), unguarded))
		self.assertTrue(is_checked(Path(__file__).resolve(), guarded))
