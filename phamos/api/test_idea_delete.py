# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Deleting an idea: only its creator may do it, and votes do not block it."""

import frappe
from phamos.tests.compat import FrappeTestCase
from frappe.utils import now_datetime, today

from phamos.api.idea_delete import delete_idea

OWNER = "idea-delete-owner@example.com"
OTHER = "idea-delete-other@example.com"

TEXT_TYPES = (
	"Data",
	"Small Text",
	"Text",
	"Long Text",
	"Text Editor",
	"Markdown Editor",
	"HTML Editor",
)
NUMBER_TYPES = ("Int", "Float", "Currency", "Percent", "Check")


def make_user(email):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": email.split("@")[0],
				"user_type": "System User",
				"send_welcome_email": 0,
			}
		).insert(ignore_permissions=True)
	return email


def make_values(doctype, values=None):
	"""Values for the required fields of a doctype, so the tests do not depend on its exact fields."""
	values = dict(values or {})
	for df in frappe.get_meta(doctype).fields:
		if not df.reqd or df.default or df.fieldname in values:
			continue
		if df.fieldtype in TEXT_TYPES:
			values[df.fieldname] = "Test idea"
		elif df.fieldtype in NUMBER_TYPES:
			values[df.fieldname] = 1
		elif df.fieldtype == "Date":
			values[df.fieldname] = today()
		elif df.fieldtype == "Datetime":
			values[df.fieldname] = now_datetime()
		elif df.fieldtype == "Select":
			options = [o for o in (df.options or "").split("\n") if o]
			if options:
				values[df.fieldname] = options[0]
		elif df.fieldtype == "Link":
			values[df.fieldname] = frappe.db.get_value(df.options, {}, "name")
	return values


def vote_links():
	"""Separate doctypes that hold votes and link to an Idea: [(doctype, link fieldname)]."""
	rows = frappe.get_all(
		"DocField",
		filters={"fieldtype": "Link", "options": "Idea"},
		fields=["parent", "fieldname"],
	)
	found = []
	for row in rows:
		if row.parent == "Idea" or "vote" not in row.parent.lower():
			continue
		if frappe.db.get_value("DocType", row.parent, "istable"):
			continue
		found.append((row.parent, row.fieldname))
	return found


def vote_tables():
	"""Table fields on the Idea itself that hold votes: [(fieldname, child doctype)]."""
	return [
		(df.fieldname, df.options)
		for df in frappe.get_meta("Idea").fields
		if df.fieldtype == "Table" and "vote" in df.fieldname.lower()
	]


class TestIdeaDelete(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		make_user(OWNER)
		make_user(OTHER)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def make_idea(self):
		"""An idea created by OWNER, so OWNER is its creator."""
		frappe.set_user(OWNER)
		doc = frappe.get_doc({"doctype": "Idea", **make_values("Idea")}).insert(ignore_permissions=True)
		frappe.set_user("Administrator")
		return doc

	def test_creator_can_delete_own_idea(self):
		idea = self.make_idea()
		self.assertEqual(idea.owner, OWNER)

		frappe.set_user(OWNER)
		result = delete_idea(idea.name)
		frappe.set_user("Administrator")

		self.assertEqual(result, idea.name)
		self.assertFalse(frappe.db.exists("Idea", idea.name))

	def test_other_user_cannot_delete_idea(self):
		idea = self.make_idea()

		frappe.set_user(OTHER)
		with self.assertRaises(frappe.PermissionError):
			delete_idea(idea.name)
		frappe.set_user("Administrator")

		self.assertTrue(frappe.db.exists("Idea", idea.name))

	def test_idea_with_votes_is_deleted_and_votes_are_removed(self):
		idea = self.make_idea()

		votes = []
		for doctype, link_field in vote_links():
			vote = frappe.get_doc(
				{"doctype": doctype, **make_values(doctype, {link_field: idea.name})}
			).insert(ignore_permissions=True)
			votes.append((doctype, vote.name))

		tables = vote_tables()
		if tables:
			for fieldname, child_doctype in tables:
				idea.append(fieldname, make_values(child_doctype))
			idea.save(ignore_permissions=True)

		frappe.set_user(OWNER)
		delete_idea(idea.name)
		frappe.set_user("Administrator")

		self.assertFalse(frappe.db.exists("Idea", idea.name))
		for doctype, name in votes:
			self.assertFalse(frappe.db.exists(doctype, name))
