# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Deleting an Idea: only the owner may do it, and child ideas stay."""

import frappe
from frappe.model import no_value_fields
from phamos.tests.compat import FrappeTestCase
from frappe.utils import today

from phamos.personal_cockpit.idea_delete import delete_idea

OWNER = "idea-delete-owner@example.com"
OTHER = "idea-delete-other@example.com"


def _make_user(email):
    if frappe.db.exists("User", email):
        return
    frappe.get_doc(
        {
            "doctype": "User",
            "email": email,
            "first_name": "Idea Delete",
            "send_welcome_email": 0,
        }
    ).insert(ignore_permissions=True)


def _required_values():
    """A value for every required field of Idea that has no default."""
    values = {}
    for df in frappe.get_meta("Idea").fields:
        if not df.reqd or df.default or df.fieldtype in no_value_fields:
            continue
        if df.fieldtype in ("Int", "Float", "Currency", "Percent", "Check"):
            values[df.fieldname] = 1
        elif df.fieldtype == "Date":
            values[df.fieldname] = today()
        elif df.fieldtype == "Select":
            options = [o for o in (df.options or "").split("\n") if o]
            values[df.fieldname] = options[0] if options else ""
        elif df.fieldtype == "Link":
            found = frappe.get_all(df.options, limit=1, pluck="name")
            if found:
                values[df.fieldname] = found[0]
        else:
            values[df.fieldname] = "Test " + df.fieldname
    return values


def _make_idea(owner, spawned_from=None):
    values = _required_values()
    values["doctype"] = "Idea"
    if spawned_from:
        values["spawned_from"] = spawned_from
    doc = frappe.get_doc(values).insert(ignore_permissions=True)
    doc.db_set("owner", owner, update_modified=False)
    return doc.name


class TestIdeaDelete(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        _make_user(OWNER)
        _make_user(OTHER)

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.db.rollback()

    def test_owner_can_delete_their_idea(self):
        name = _make_idea(OWNER)
        frappe.set_user(OWNER)

        result = delete_idea(name)

        frappe.set_user("Administrator")
        self.assertEqual(result, {"deleted": name})
        self.assertFalse(frappe.db.exists("Idea", name))

    def test_another_user_cannot_delete_the_idea(self):
        name = _make_idea(OWNER)
        frappe.set_user(OTHER)

        with self.assertRaises(frappe.PermissionError):
            delete_idea(name)

        frappe.set_user("Administrator")
        self.assertTrue(frappe.db.exists("Idea", name))

    def test_child_idea_stays_when_the_parent_is_deleted(self):
        parent = _make_idea(OWNER)
        child = _make_idea(OWNER, spawned_from=parent)
        frappe.set_user(OWNER)

        delete_idea(parent)

        frappe.set_user("Administrator")
        self.assertFalse(frappe.db.exists("Idea", parent))
        self.assertTrue(frappe.db.exists("Idea", child))

    def test_empty_name_is_refused(self):
        name = _make_idea(OWNER)
        frappe.set_user(OWNER)

        with self.assertRaises(frappe.ValidationError):
            delete_idea("")

        frappe.set_user("Administrator")
        self.assertTrue(frappe.db.exists("Idea", name))
