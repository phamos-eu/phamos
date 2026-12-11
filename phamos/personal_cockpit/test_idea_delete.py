# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Delete Idea: only the owner can delete, and child ideas stay."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now_datetime, today

from phamos.personal_cockpit.idea_delete import delete_idea

OWNER = "idea-delete-owner@example.com"
OTHER = "idea-delete-other@example.com"

LAYOUT = (
	"Section Break",
	"Column Break",
	"Tab Break",
	"HTML",
	"Button",
	"Table",
	"Table MultiSelect",
	"Image",
	"Attach",
	"Attach Image",
	"Fold",
	"Heading",
)


def _make_user(email):
	if frappe.db.exists("User", email):
		return
	frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": "Idea Test",
			"send_welcome_email": 0,
			"enabled": 1,
		}
	).insert(ignore_permissions=True)


def _value_for(df):
	"""A simple value for a required field, or None when there is no safe one."""
	ft = df.fieldtype
	if ft == "Select":
		options = [o for o in (df.options or "").split("\n") if o]
		return options[0] if options else None
	if ft == "Link":
		if df.options == "User":
			return OWNER
		return frappe.db.get_value(df.options, {}, "name")
	if ft in ("Int", "Check"):
		return 1
	if ft in ("Float", "Currency", "Percent"):
		return 1
	if ft == "Date":
		return today()
	if ft == "Datetime":
		return now_datetime()
	if ft == "Time":
		return "10:00:00"
	return "Test idea"


def _make_idea(user, **values):
	"""Insert an Idea as `user` so that user becomes its owner. Required fields are filled."""
	data = {"doctype": "Idea"}
	for df in frappe.get_meta("Idea").fields:
		if not df.reqd or df.fieldtype in LAYOUT or df.default or df.fieldname in values:
			continue
		value = _value_for(df)
		if value is not None:
			data[df.fieldname] = value
	data.update(values)

	frappe.set_user(user)
	try:
		return frappe.get_doc(data).insert(ignore_permissions=True)
	finally:
		frappe.set_user("Administrator")


class TestIdeaDelete(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		_make_user(OWNER)
		_make_user(OTHER)
		self.created = []

	def tearDown(self):
		frappe.set_user("Administrator")
		for name in reversed(self.created):
			if frappe.db.exists("Idea", name):
				frappe.delete_doc("Idea", name, force=True, ignore_permissions=True)

	def _idea(self, user=OWNER, **values):
		idea = _make_idea(user, **values)
		self.created.append(idea.name)
		return idea

	def test_owner_deletes_their_idea(self):
		idea = self._idea()
		self.assertTrue(frappe.db.exists("Idea", idea.name))

		frappe.set_user(OWNER)
		try:
			result = delete_idea(idea.name)
		finally:
			frappe.set_user("Administrator")

		self.assertEqual(result, {"deleted": idea.name})
		self.assertFalse(frappe.db.exists("Idea", idea.name))

	def test_another_user_cannot_delete(self):
		idea = self._idea()

		frappe.set_user(OTHER)
		try:
			with self.assertRaises(frappe.PermissionError):
				delete_idea(idea.name)
		finally:
			frappe.set_user("Administrator")

		self.assertTrue(frappe.db.exists("Idea", idea.name))

	def test_child_idea_stays_after_parent_is_deleted(self):
		parent = self._idea()
		child = self._idea(spawned_from=parent.name)

		frappe.set_user(OWNER)
		try:
			delete_idea(parent.name)
		finally:
			frappe.set_user("Administrator")

		self.assertFalse(frappe.db.exists("Idea", parent.name))
		self.assertTrue(frappe.db.exists("Idea", child.name))

	def test_empty_name_is_refused(self):
		frappe.set_user(OWNER)
		try:
			with self.assertRaises(Exception):
				delete_idea("")
		finally:
			frappe.set_user("Administrator")
