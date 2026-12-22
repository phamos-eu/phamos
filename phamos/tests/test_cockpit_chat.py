# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The cockpit chat: one private Raven channel per cockpit, linked to its department, for those
who may open the cockpit. First cockpit: General Management."""

from unittest import skipUnless

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.api import general_management_spa as gm
from phamos.setup.general_management import GENERAL_MANAGEMENT_ROLE

MANAGER = "cockpit-chat-manager@example.com"
COLLEAGUE = "cockpit-chat-colleague@example.com"
OUTSIDER = "cockpit-chat-outsider@example.com"  # Raven user without the cockpit's role
WORKSPACE = "cockpit-chat-test"
DEPARTMENT_NAME = "Cockpit Chat Test"


def _ensure_user(email, roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	missing = set(roles) - set(frappe.get_roles(email))
	if missing:
		frappe.get_doc("User", email).add_roles(*missing)


def _members(channel_id):
	return set(frappe.get_all("Raven Channel Member", filters={"channel_id": channel_id}, pluck="user_id"))


@skipUnless("raven" in frappe.get_installed_apps(), "Raven is not installed")
class TestCockpitChat(FrappeTestCase):
	def setUp(self):
		_ensure_user(MANAGER, ("Raven User", GENERAL_MANAGEMENT_ROLE))
		_ensure_user(COLLEAGUE, ("Raven User", GENERAL_MANAGEMENT_ROLE))
		_ensure_user(OUTSIDER, ("Raven User",))
		self._settings = {
			(doctype, field): frappe.db.get_single_value(doctype, field)
			for doctype, field in (
				("phamos Settings", "enable_issue_chat"),
				("phamos Settings", "issue_chat_workspace"),
				("Cockpit Settings", "general_management_department"),
			)
		}
		if not frappe.db.exists("Raven Workspace", WORKSPACE):
			frappe.get_doc({"doctype": "Raven Workspace", "workspace_name": WORKSPACE, "type": "Private"}).insert(
				ignore_permissions=True
			)
		company = frappe.db.get_value("Company", "phamos", "name") or frappe.db.get_value("Company", {}, "name")
		self.department = frappe.db.get_value("Department", {"department_name": DEPARTMENT_NAME, "company": company})
		if not self.department:
			self.department = (
				frappe.get_doc({"doctype": "Department", "department_name": DEPARTMENT_NAME, "company": company})
				.insert(ignore_permissions=True)
				.name
			)
		frappe.db.set_single_value("phamos Settings", "enable_issue_chat", 1)
		frappe.db.set_single_value("phamos Settings", "issue_chat_workspace", WORKSPACE)
		frappe.db.set_single_value("Cockpit Settings", "general_management_department", self.department)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		# as in test_issue_chat: a DDL statement may have committed the settings
		changed = {key: value for key, value in self._settings.items() if frappe.db.get_single_value(*key) != value}
		if changed:
			for (doctype, field), value in changed.items():
				frappe.db.set_single_value(doctype, field, value)
			frappe.db.commit()  # nosemgrep: undoing what a DDL statement committed

	def test_one_private_channel_for_the_cockpit_and_people_join_themselves(self):
		frappe.set_user(MANAGER)
		self.assertEqual(gm.get_cockpit_chat_record(), self.department)
		self.assertIsNone(gm.get_department_chat(self.department)["channel_id"])

		state = gm.ensure_department_chat(self.department)
		channel = frappe.get_doc("Raven Channel", state["channel_id"])
		self.assertEqual(channel.type, "Private")
		self.assertEqual(channel.channel_name, "general-management-cockpit")
		self.assertEqual((channel.linked_doctype, channel.linked_document), ("Department", self.department))
		self.assertEqual(_members(channel.name), {MANAGER})
		self.assertTrue(state["is_member"])

		frappe.set_user(COLLEAGUE)
		self.assertFalse(gm.get_department_chat(self.department)["is_member"])
		self.assertEqual(gm.ensure_department_chat(self.department)["channel_id"], channel.name)
		self.assertEqual(_members(channel.name), {MANAGER, COLLEAGUE})
		self.assertEqual(frappe.db.count("Raven Channel", {"linked_doctype": "Department", "linked_document": self.department}), 1)
		intro = frappe.get_all("Raven Message", filters={"channel_id": channel.name, "message_type": ("!=", "System")}, pluck="text")
		self.assertEqual(intro, ["<p>Chat of the General Management Cockpit</p>"])

	def test_only_the_cockpit_department_and_only_its_people(self):
		frappe.set_user(MANAGER)
		with self.assertRaises(frappe.PermissionError):
			gm.get_department_chat("Some Other Department")
		channel_id = gm.ensure_department_chat(self.department)["channel_id"]

		frappe.set_user(OUTSIDER)
		with self.assertRaises(frappe.PermissionError):
			gm.ensure_department_chat(self.department)

		# nor can a member add them in Raven
		frappe.set_user("Administrator")
		outsider = frappe.db.get_value("Raven User", {"user": OUTSIDER}, "name")
		with self.assertRaises(frappe.PermissionError):
			frappe.get_doc({"doctype": "Raven Channel Member", "channel_id": channel_id, "user_id": outsider}).insert(
				ignore_permissions=True
			)
