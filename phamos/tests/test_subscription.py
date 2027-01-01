# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Double opt-in for an Email Group: nobody is on the list before the link in the email was opened."""

import re
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import frappe

from phamos.marketing import subscription
from phamos.tests.compat import FrappeTestCase

EMAIL = "subscriber@example.com"


class TestSubscription(FrappeTestCase):
	def setUp(self):
		title = f"_Test Group {frappe.generate_hash(length=6)}"
		self.group = frappe.get_doc({"doctype": "Email Group", "title": title}).insert().name

	def members(self):
		return frappe.get_all("Email Group Member", {"email_group": self.group}, pluck="email")

	def link(self):
		with patch("frappe.sendmail") as sendmail:
			subscription.send_confirmation(EMAIL, self.group)
		self.assertEqual(sendmail.call_args.args, (EMAIL,))
		return urlparse(re.search(r'href="([^"]+)"', sendmail.call_args.kwargs["content"]).group(1))

	def open(self, query):
		"""Opens the link as a visitor. The commit is left out, so the test leaves nothing behind."""
		params = {key: values[0] for key, values in parse_qs(query).items()}
		request = frappe._dict(query_string=query.encode(), method="GET")
		with patch.object(frappe.local, "request", request, create=True), patch.object(frappe.db, "commit"):
			try:
				subscription.confirm_subscription(params["email"], params["email_group"])
			finally:
				frappe.flags.ignore_permissions = False

	def test_the_link_adds_the_address_and_nothing_is_stored_before(self):
		link = self.link()
		self.assertEqual(link.path, f"/api/method/{subscription.CONFIRM_METHOD}")
		self.assertEqual(self.members(), [])
		self.open(link.query)
		self.assertEqual(self.members(), [EMAIL])

	def test_a_changed_link_adds_nobody(self):
		self.open(self.link().query.replace("subscriber", "somebody"))
		self.assertEqual(self.members(), [])

	def test_links_sent_before_version_16_still_arrive_here(self):
		old = "frappe.email.doctype.newsletter.newsletter.confirm_subscription"
		self.assertEqual(frappe.get_hooks("override_whitelisted_methods")[old][-1], f"{subscription.__name__}.confirm_subscription")
