# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Who may create BookStack users from Frappe. Runs against a fake BookStack, so no network is needed:
    bench --site <site> run-tests --module phamos.tests.test_bookstack_provisioning
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.bookstack_integration import provisioning

INSTANCE = "BS Provisioning Test"
EMAIL = "new.person@example.com"


class FakeBookstack:
	"""Answers like BookStack's REST API; records every request."""

	requests: list = []

	def __init__(self, instance):
		pass

	def get(self, path, params=None):
		FakeBookstack.requests.append(("GET", path))
		return {"data": []}

	def paginate(self, path, params=None, page_size=None):
		FakeBookstack.requests.append(("GET", path))
		yield {"id": 1, "display_name": "Admin"}

	def post(self, path, json=None):
		FakeBookstack.requests.append(("POST", path))
		return {"id": 7, **json}


def _user(email, roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc({
			"doctype": "User", "email": email, "first_name": "Bookstack Test", "send_welcome_email": 0,
			"roles": [{"role": r} for r in roles],
		}).insert(ignore_permissions=True)
	return email


class TestBookstackProvisioning(FrappeTestCase):
	def setUp(self):
		frappe.db.savepoint("bookstack_provisioning")
		frappe.get_doc({
			"doctype": "Bookstack Configuration", "title": INSTANCE, "enabled": 1,
			"instance_url": "https://doku.example.test", "token_id": "id", "token_secret": "secret",
		}).insert(ignore_permissions=True)
		FakeBookstack.requests = []
		client = patch.object(provisioning, "BookstackClient", FakeBookstack)
		client.start()
		self.addCleanup(client.stop)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="bookstack_provisioning")

	def test_only_who_may_change_the_configuration_creates_users(self):
		calls = (
			lambda: provisioning.create_user(INSTANCE, "New Person", EMAIL, role="Admin"),
			lambda: provisioning.bulk_create_users(INSTANCE, f"New Person,{EMAIL},Admin"),
		)
		for email, roles in (
			("bs-prov-other@example.com", ["Blogger"]),
			("bs-prov-user@example.com", ["Bookstack User"]),
		):
			frappe.set_user(_user(email, roles))
			for call in calls:
				with self.subTest(roles=roles), self.assertRaises(frappe.PermissionError):
					call()
			frappe.set_user("Administrator")
		self.assertEqual(FakeBookstack.requests, [], "nothing reaches BookStack")

		frappe.set_user(_user("bs-prov-manager@example.com", ["Bookstack Manager"]))
		created, bulk = (call() for call in calls)
		self.assertEqual(created["status"], "created")
		self.assertEqual(created["user"]["roles"], [1])
		self.assertEqual(bulk["created"], [{"email": EMAIL, "id": 7}])
		self.assertEqual(FakeBookstack.requests.count(("POST", "users")), 2)

	def test_only_post_is_accepted(self):
		for method in (provisioning.create_user, provisioning.bulk_create_users):
			self.assertEqual(frappe.allowed_http_methods_for_whitelisted_func[method], ["POST"])
