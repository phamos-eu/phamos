# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The GitLab webhook's secret (#2507): no event is processed without it, and "Set Webhooks" brings
a new one to every project. No request leaves the site in these tests."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from cryptography.fernet import Fernet
from phamos.tests.compat import FrappeTestCase
from frappe.utils.password import set_encrypted_password

from phamos.gitlab_integration import gitlab_group_utils, gitlab_utils

UTILS = "phamos.gitlab_integration.gitlab_utils"
GROUP_UTILS = "phamos.gitlab_integration.gitlab_group_utils"
SECRET = "test-webhook-sécret"
BASE = "https://erp.example.com"
RECEIVER = "/api/method/phamos.gitlab_integration.gitlab_utils.gitlab_webhook_receiver"


def store_secret(secret):
	"""The secret as GitLab Settings stores it; rolled back with the test."""
	set_encrypted_password("GitLab Settings", "GitLab Settings", secret, "webhook_secret")


def remove_secret():
	frappe.db.delete(
		"__Auth", {"doctype": "GitLab Settings", "name": "GitLab Settings", "fieldname": "webhook_secret"}
	)


def other_encryption_key():
	"""The site's encryption_key was changed: what is stored can't be read any more."""
	return patch("frappe.utils.password.get_encryption_key", return_value=Fernet.generate_key().decode())


class TestWebhookReceiver(FrappeTestCase):
	def setUp(self):
		frappe.db.savepoint("webhook_test")
		frappe.cache.delete_value(gitlab_utils.WEBHOOK_SECRET_WARNED_KEY)
		self.before = (getattr(frappe.local, "request", None), frappe.local.response, frappe.local.message_log)
		frappe.local.response = frappe._dict()
		frappe.local.message_log = []
		for name in ("_handle_issue_webhook", "_handle_note_webhook"):
			patcher = patch(f"{UTILS}.{name}")
			setattr(self, name, patcher.start())
			self.addCleanup(patcher.stop)
		patcher = patch(f"{UTILS}.frappe.log_error")
		self.log_error = patcher.start()
		self.addCleanup(patcher.stop)

	def tearDown(self):
		frappe.local.request, frappe.local.response, frappe.local.message_log = self.before
		frappe.cache.delete_value(gitlab_utils.WEBHOOK_SECRET_WARNED_KEY)
		frappe.db.rollback(save_point="webhook_test")

	def send(self, token=None, event="Issue Hook"):
		headers = {"X-Gitlab-Event": event}
		if token is not None:
			headers["X-Gitlab-Token"] = token
		frappe.local.request = SimpleNamespace(headers=headers, data=json.dumps({"object_attributes": {}}))
		return gitlab_utils.gitlab_webhook_receiver()

	def assert_refused(self, answer):
		self.assertEqual(answer, {"error": "Unauthorized"})
		self.assertEqual(frappe.local.response.http_status_code, 401)
		self._handle_issue_webhook.assert_not_called()
		self._handle_note_webhook.assert_not_called()

	def test_the_right_secret_is_processed(self):
		store_secret("plain-secret")
		self.assertEqual(self.send("plain-secret"), {"status": "ok"})
		self._handle_issue_webhook.assert_called_once()

	def test_a_wrong_missing_or_empty_token_is_refused(self):
		store_secret(SECRET)
		for token in ("wrong", "wröng", "", None):
			with self.subTest(token=token):
				self.assert_refused(self.send(token))

	def test_without_a_secret_nothing_is_processed(self):
		remove_secret()
		for token in (None, "", "anything"):
			with self.subTest(token=token):
				self.assert_refused(self.send(token))

	def test_an_unreadable_secret_lets_nobody_in(self):
		store_secret(SECRET)
		with other_encryption_key():
			for token in (None, "", SECRET):
				with self.subTest(token=token):
					self.assert_refused(self.send(token))
		# the answer goes to a guest: nothing about the site's encryption key in it
		self.assertEqual(frappe.local.message_log, [])

	def test_the_missing_secret_is_logged_once_not_per_request(self):
		remove_secret()
		for _i in range(3):
			self.send("anything")
		self.log_error.assert_called_once()


class FakeGitLab:
	"""GitLab's hooks API for one project, in memory."""

	def __init__(self, hooks=(), list_status=200, put_status=200):
		self.hooks = {h["id"]: dict(h) for h in hooks}
		self.list_status, self.put_status = list_status, put_status
		self.tests = []

	def _answer(self, status, body=None):
		return MagicMock(status_code=status, json=lambda: body, text="answer")

	def get(self, url, **kwargs):
		return self._answer(self.list_status, [dict(h) for h in self.hooks.values()])

	def put(self, url, json=None, **kwargs):
		if self.put_status == 200:
			self.hooks[int(url.rsplit("/", 1)[1])].update(json)
		return self._answer(self.put_status)

	def post(self, url, json=None, **kwargs):
		if "/test/" in url:
			self.tests.append(url)
			return self._answer(201)
		new = max(self.hooks, default=0) + 1
		self.hooks[new] = {"id": new, **json}
		return self._answer(201)

	def delete(self, url, **kwargs):
		del self.hooks[int(url.rsplit("/", 1)[1])]
		return self._answer(204)


def hook(id, url=BASE + RECEIVER, **values):
	return {"id": id, "url": url, "issues_events": True, "note_events": True, "merge_requests_events": True,
		"alert_status": "executable", **values}


class TestSetWebhooks(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")

	def register(self, gitlab, secret="new-secret", base=BASE):
		settings = frappe._dict(gitlab_url="https://git.example.com", webhook_base_url=base)
		project = frappe._dict(name="P", project_id=7, title="Project")
		get_all = frappe.get_all

		def only_this_project(doctype, *args, **kwargs):
			return [project] if doctype == "GitLab Project" else get_all(doctype, *args, **kwargs)

		with patch(f"{UTILS}.requests", gitlab), patch(f"{UTILS}.get_gitlab_headers", return_value={}), patch(
			f"{UTILS}.get_webhook_secret", return_value=secret
		), patch(f"{UTILS}.frappe.get_single", return_value=settings), patch(
			f"{UTILS}.frappe.get_all", side_effect=only_this_project
		):
			return gitlab_utils.register_webhooks_for_all_projects()

	def test_an_existing_webhook_gets_the_new_secret(self):
		gitlab = FakeGitLab([hook(1)])
		self.register(gitlab)
		self.assertEqual(list(gitlab.hooks), [1])
		self.assertEqual(gitlab.hooks[1]["token"], "new-secret")
		# GitLab wants the address in every change
		self.assertEqual(gitlab.hooks[1]["url"], BASE + RECEIVER)

	def test_the_tls_check_of_an_existing_webhook_stays_on(self):
		gitlab = FakeGitLab([hook(1, enable_ssl_verification=True)])
		self.register(gitlab)
		self.assertEqual(gitlab.hooks[1]["token"], "new-secret")
		self.assertTrue(gitlab.hooks[1]["enable_ssl_verification"])

	def test_an_older_webhook_also_gets_the_new_events(self):
		gitlab = FakeGitLab([hook(1, note_events=False, merge_requests_events=False)])
		self.register(gitlab)
		self.assertTrue(gitlab.hooks[1]["note_events"] and gitlab.hooks[1]["merge_requests_events"])

	def test_a_new_project_gets_a_webhook_with_the_secret(self):
		gitlab = FakeGitLab()
		self.register(gitlab, base=BASE + "/")
		self.assertEqual([(h["url"], h["token"]) for h in gitlab.hooks.values()], [(BASE + RECEIVER, "new-secret")])

	def test_a_second_webhook_to_this_site_is_removed_others_stay(self):
		gitlab = FakeGitLab([
			hook(1, BASE + "/" + RECEIVER),  # registered with a slash at the end of the base URL
			hook(2),
			hook(3, "https://develop.example.com" + RECEIVER),
			hook(4, BASE + "/api/method/another.app.receiver"),
		])
		self.register(gitlab)
		self.assertEqual(sorted(gitlab.hooks), [2, 3, 4])
		self.assertEqual(gitlab.hooks[2]["token"], "new-secret")
		self.assertNotIn("token", gitlab.hooks[3])
		self.assertNotIn("token", gitlab.hooks[4])

	def test_the_second_webhook_stays_when_the_first_could_not_be_updated(self):
		gitlab = FakeGitLab([hook(1), hook(2, BASE + "/" + RECEIVER)], put_status=500)
		self.assertIn("❌", self.register(gitlab))
		self.assertEqual(sorted(gitlab.hooks), [1, 2])

	def test_no_second_webhook_when_the_list_can_not_be_read(self):
		gitlab = FakeGitLab([hook(1)], list_status=403)
		self.assertIn("❌", self.register(gitlab))
		self.assertEqual(list(gitlab.hooks), [1])

	def test_a_webhook_gitlab_switched_off_is_tested_to_switch_it_on(self):
		gitlab = FakeGitLab([hook(1, alert_status="disabled")])
		self.register(gitlab)
		# a push event: the receiver answers it with 200 and does nothing else
		self.assertEqual([url.rsplit("/", 1)[1] for url in gitlab.tests], ["push_events"])

	def test_without_a_secret_nothing_is_registered(self):
		gitlab = FakeGitLab([hook(1)])
		with self.assertRaises(frappe.ValidationError):
			self.register(gitlab, secret=None)
		self.assertNotIn("token", gitlab.hooks[1])

	def test_only_who_may_change_the_settings(self):
		frappe.set_user("Guest")
		gitlab = FakeGitLab([hook(1)])
		with self.assertRaises(frappe.PermissionError):
			self.register(gitlab)
		self.assertNotIn("token", gitlab.hooks[1])


class TestNewProject(FrappeTestCase):
	def create(self, secret, base=BASE):
		settings = frappe._dict(gitlab_url="https://git.example.com", webhook_base_url=base)
		requests = MagicMock()
		requests.post.return_value = MagicMock(status_code=201, json=lambda: {"id": 7})
		with patch(f"{GROUP_UTILS}.requests", requests), patch(
			f"{GROUP_UTILS}.get_gitlab_headers", return_value={"PRIVATE-TOKEN": "t"}
		), patch(f"{UTILS}.get_webhook_secret", return_value=secret), patch(
			f"{GROUP_UTILS}.frappe.get_single", return_value=settings
		):
			try:
				gitlab_group_utils.create_gitlab_project("New", 1)
			finally:
				self.posts = requests.post.call_args_list

	def test_the_webhook_has_the_secret_and_all_events(self):
		self.create("new-secret")
		payload = self.posts[1].kwargs["json"]
		self.assertEqual(payload["token"], "new-secret")
		self.assertTrue(payload["issues_events"] and payload["note_events"] and payload["merge_requests_events"])

	def test_without_a_secret_no_project_is_created(self):
		with self.assertRaises(frappe.ValidationError):
			self.create(None)
		self.assertEqual(self.posts, [])

	def test_without_webhooks_a_project_needs_no_secret(self):
		self.create(None, base=None)
		self.assertEqual(len(self.posts), 1)
