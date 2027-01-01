from datetime import datetime
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now
from rq.timeouts import JobTimeoutException

from phamos.gitlab_integration import gitlab_utils, merge_requests


# setUp patches them on the module; the tests of the functions themselves need the real ones
_real_get_issue_parent = gitlab_utils.get_issue_parent
_real_get_issue_parents = gitlab_utils.get_issue_parents


def _gitlab_issue(iid, title="Title", updated_at="2026-12-16T10:00:00.000Z", confidential=False):
	"""An issue the way GitLab's REST API returns it."""
	return {
		"iid": iid,
		"title": title,
		"description": "Text",
		"state": "opened",
		"due_date": None,
		"assignee": None,
		"web_url": f"https://git.example/p/-/issues/{iid}",
		"labels": ["Bug"],
		"created_at": "2026-11-01T09:00:00.000Z",
		"closed_at": None,
		"updated_at": updated_at,
		"milestone": None,
		"confidential": confidential,
		"time_stats": {"time_estimate": 3600, "total_time_spent": 0},
	}


class TestGitLabIssueSync(FrappeTestCase):
	def setUp(self):
		self.project_id = str(frappe.db.sql("select floor(900000000 + rand() * 99999999)")[0][0])
		doc = frappe.get_doc(
			{
				"doctype": "GitLab Project",
				"name": self.project_id,
				"project_id": self.project_id,
				"title": "Sync Test",
				"namespace": "group/sync-test",
			}
		)
		doc.owner = doc.modified_by = "Administrator"
		doc.creation = doc.modified = now()
		doc.db_insert()

		self.gitlab_issues = []
		self.real_get_single_value = frappe.db.get_single_value
		patches = [
			patch.object(gitlab_utils.frappe.db, "commit"),
			patch.object(
				gitlab_utils, "get_issues_for_project", side_effect=lambda *a, **kw: self.gitlab_issues
			),
			patch.object(gitlab_utils, "get_issue_parents", return_value={}),
			patch.object(gitlab_utils, "sync_cycle_start_label_from_gitlab"),
			patch.object(gitlab_utils, "_sync_label_ledger_safely"),
			patch.object(gitlab_utils.frappe.db, "get_single_value", side_effect=self.single_value),
		]
		self.mocks = {p.attribute: p.start() for p in patches}
		for p in patches:
			self.addCleanup(p.stop)

	def single_value(self, doctype, field, *args, **kwargs):
		if (doctype, field) == ("GitLab Settings", "cycle_time_trigger_label"):
			return "Working"
		return self.real_get_single_value(doctype, field, *args, **kwargs)

	def project(self):
		return frappe.db.get_value(
			"GitLab Project", self.project_id, gitlab_utils._PROJECT_SYNC_FIELDS, as_dict=True
		)

	def sync(self, full):
		for mock in self.mocks.values():
			mock.reset_mock()
		gitlab_utils._sync_project_issues(self.project(), full=full)

	def issue_name(self, iid):
		return f"{self.project_id}-{iid}"

	def test_creates_issues_and_records_last_synced(self):
		self.gitlab_issues = [_gitlab_issue(1), _gitlab_issue(2)]
		project_modified = frappe.db.get_value("GitLab Project", self.project_id, "modified")

		self.sync(full=True)

		self.assertEqual(frappe.db.get_value("GitLab Issue", self.issue_name(1), "title"), "Title")
		self.assertEqual(frappe.db.get_value("GitLab Issue", self.issue_name(2), "time_estimate_hours"), 1)
		self.assertTrue(frappe.db.get_value("GitLab Project", self.project_id, "last_synced"))
		# last_synced is written without touching modified
		self.assertEqual(frappe.db.get_value("GitLab Project", self.project_id, "modified"), project_modified)

	def test_confidential_follows_gitlab(self):
		self.gitlab_issues = [_gitlab_issue(1, confidential=True), _gitlab_issue(2)]
		self.sync(full=True)
		self.assertEqual(frappe.db.get_value("GitLab Issue", self.issue_name(1), "confidential"), 1)
		self.assertEqual(frappe.db.get_value("GitLab Issue", self.issue_name(2), "confidential"), 0)
		self.gitlab_issues = [_gitlab_issue(1, confidential=False), _gitlab_issue(2)]
		self.sync(full=True)
		self.assertEqual(frappe.db.get_value("GitLab Issue", self.issue_name(1), "confidential"), 0)

	def test_unchanged_issue_is_not_saved_again(self):
		self.gitlab_issues = [_gitlab_issue(1), _gitlab_issue(2)]
		self.sync(full=True)
		frappe.db.set_value(
			"GitLab Issue", self.issue_name(1), "modified", "2026-01-01 00:00:00", update_modified=False
		)
		frappe.db.set_value(
			"GitLab Issue", self.issue_name(2), "modified", "2026-01-01 00:00:00", update_modified=False
		)

		self.gitlab_issues = [_gitlab_issue(1), _gitlab_issue(2, title="Renamed")]
		self.sync(full=True)

		self.assertEqual(
			str(frappe.db.get_value("GitLab Issue", self.issue_name(1), "modified")), "2026-01-01 00:00:00"
		)
		self.assertEqual(frappe.db.get_value("GitLab Issue", self.issue_name(2), "title"), "Renamed")
		self.assertNotEqual(
			str(frappe.db.get_value("GitLab Issue", self.issue_name(2), "modified")), "2026-01-01 00:00:00"
		)

	def test_incremental_sync_asks_gitlab_only_for_changes_since_last_sync(self):
		frappe.db.set_value("GitLab Project", self.project_id, "last_synced", "2026-12-16 12:00:00")

		with patch.object(gitlab_utils, "_system_to_utc", return_value=datetime(2026, 12, 16, 11, 0)):
			self.sync(full=False)
		self.assertEqual(
			self.mocks["get_issues_for_project"].call_args.kwargs["updated_after"], "2026-12-16T10:30:00Z"
		)

		self.sync(full=True)
		self.assertIsNone(self.mocks["get_issues_for_project"].call_args.kwargs["updated_after"])

	def test_never_synced_project_gets_every_issue(self):
		self.sync(full=False)
		self.assertIsNone(self.mocks["get_issues_for_project"].call_args.kwargs["updated_after"])

	def test_label_history_and_parent_only_for_changed_issues(self):
		old = _gitlab_issue(1, updated_at="2026-10-01T10:00:00.000Z")
		recent = _gitlab_issue(2, updated_at="2026-12-16T10:00:00.000Z")
		self.gitlab_issues = [old, recent]
		self.sync(full=True)  # first sync: both are new, both are looked at
		self.assertEqual(self.mocks["sync_cycle_start_label_from_gitlab"].call_count, 2)

		frappe.db.set_value("GitLab Project", self.project_id, "last_synced", "2026-12-01 00:00:00")
		with patch.object(gitlab_utils, "_system_to_utc", return_value=datetime(2026, 12, 1)):
			self.sync(full=False)
		self.mocks["sync_cycle_start_label_from_gitlab"].assert_called_once_with(self.issue_name(2))
		self.mocks["get_issue_parents"].assert_called_once_with("group/sync-test", ["2"])

		# the full sync checks every parent, but label history still only for changed issues
		with patch.object(gitlab_utils, "_system_to_utc", return_value=datetime(2026, 12, 1)):
			self.sync(full=True)
		self.mocks["sync_cycle_start_label_from_gitlab"].assert_called_once_with(self.issue_name(2))
		self.mocks["get_issue_parents"].assert_called_once_with("group/sync-test", ["1", "2"])

	def test_no_label_history_once_the_cycle_start_is_known(self):
		self.gitlab_issues = [_gitlab_issue(1)]
		self.sync(full=True)
		frappe.db.set_value(
			"GitLab Issue", self.issue_name(1), "cycle_start_label_set_at", "2026-12-01 10:00:00"
		)

		self.sync(full=True)

		self.mocks["sync_cycle_start_label_from_gitlab"].assert_not_called()

	def test_parent_is_linked(self):
		self.gitlab_issues = [_gitlab_issue(1), _gitlab_issue(2)]
		self.mocks["get_issue_parents"].return_value = {"2": "1"}

		self.sync(full=True)

		self.assertEqual(
			frappe.db.get_value("GitLab Issue", self.issue_name(2), "parent_issue"), self.issue_name(1)
		)
		self.assertFalse(frappe.db.get_value("GitLab Issue", self.issue_name(1), "parent_issue"))

	def test_deleted_issues_are_flagged_only_by_a_full_sync(self):
		self.gitlab_issues = [_gitlab_issue(1), _gitlab_issue(2), _gitlab_issue(3)]
		self.sync(full=True)

		# an incremental fetch only returns what changed, so a missing issue means nothing
		self.gitlab_issues = [_gitlab_issue(1), _gitlab_issue(2)]
		self.sync(full=False)
		self.assertEqual(frappe.db.get_value("GitLab Issue", self.issue_name(3), "deleted_in_gitlab"), 0)

		self.sync(full=True)
		self.assertEqual(frappe.db.get_value("GitLab Issue", self.issue_name(3), "deleted_in_gitlab"), 1)

	def test_system_time_is_turned_into_utc(self):
		with patch.object(gitlab_utils, "get_system_timezone", return_value="Asia/Karachi"):
			self.assertEqual(
				gitlab_utils._system_to_utc("2026-12-16 22:30:00"), datetime(2026, 12, 16, 17, 30)
			)

	def test_full_sync_queues_one_job_per_project(self):
		with (
			patch.object(gitlab_utils, "sync_projects_only"),
			patch.object(gitlab_utils, "sync_gitlab_milestones"),
			patch.object(gitlab_utils.frappe, "enqueue") as enqueue,
			patch(
				"phamos.gitlab_integration.merge_requests.sync_all_merge_requests_background"
			) as merge_requests,
		):
			gitlab_utils.sync_gitlab_data()

		job_ids = [c.kwargs.get("job_id") for c in enqueue.call_args_list]
		self.assertIn(f"gitlab_issue_sync_{self.project_id}", job_ids)
		self.assertIn("gitlab_release_sync", job_ids)
		self.assertTrue(all(c.kwargs.get("deduplicate") for c in enqueue.call_args_list))
		merge_requests.assert_called_once()

	# --- RQ job timeout (#2451) -------------------------------------------------------------------

	def test_job_timeout_stops_the_issue_loop(self):
		"""A timeout is not logged as one issue's error and the loop doesn't run on."""
		self.gitlab_issues = [_gitlab_issue(1), _gitlab_issue(2)]
		self.mocks["sync_cycle_start_label_from_gitlab"].side_effect = JobTimeoutException("timed out")

		with patch.object(gitlab_utils.frappe, "log_error") as log_error:
			with self.assertRaises(JobTimeoutException):
				self.sync(full=False)

		self.assertEqual(self.mocks["sync_cycle_start_label_from_gitlab"].call_count, 1)
		log_error.assert_not_called()

	def test_job_timeout_stops_the_parent_loop(self):
		self.gitlab_issues = [_gitlab_issue(1), _gitlab_issue(2)]
		self.mocks["get_issue_parents"].return_value = {"1": "2", "2": "1"}
		with (
			patch.object(
				gitlab_utils.frappe.db, "set_value", side_effect=JobTimeoutException("timed out")
			) as set_value,
			patch.object(gitlab_utils.frappe, "log_error") as log_error,
		):
			with self.assertRaises(JobTimeoutException):
				self.sync(full=False)

		self.assertEqual(set_value.call_count, 1)
		log_error.assert_not_called()

	def test_job_timeout_is_not_swallowed_by_the_project_loops(self):
		timeout = patch.object(
			gitlab_utils, "_sync_project_issues", side_effect=JobTimeoutException("timed out")
		)
		with timeout as sync_project, patch.object(gitlab_utils.frappe, "log_error") as log_error:
			with self.assertRaises(JobTimeoutException):
				gitlab_utils.sync_all_issues(full=False)
			self.assertEqual(sync_project.call_count, 1)
			with self.assertRaises(JobTimeoutException):
				gitlab_utils.sync_project_issues_job(self.project_id)
		log_error.assert_not_called()

	def test_job_timeout_in_gitlab_calls_is_not_swallowed(self):
		timeout = JobTimeoutException("timed out")
		with (
			patch.object(gitlab_utils.requests, "post", side_effect=timeout),
			patch.object(gitlab_utils, "get_decrypted_password", return_value="token"),
			self.assertRaises(JobTimeoutException),
		):
			_real_get_issue_parent("group/sync-test", 1)

		gitlab_utils._user_email_cache.pop(987654321, None)
		with (
			patch.object(gitlab_utils.requests, "get", side_effect=timeout),
			patch.object(gitlab_utils, "get_gitlab_headers", return_value={}),
			self.assertRaises(JobTimeoutException),
		):
			gitlab_utils.get_user_email(987654321)
		self.assertNotIn(987654321, gitlab_utils._user_email_cache)

	def user_email(self, user):
		"""get_user_email for a GitLab user as GET /users/:id returns it."""
		gitlab_utils._user_email_cache.pop(987654321, None)
		self.addCleanup(gitlab_utils._user_email_cache.pop, 987654321, None)
		answer = MagicMock(status_code=200)
		answer.json.return_value = {"id": 987654321, **user}
		with (
			patch.object(gitlab_utils.requests, "get", return_value=answer),
			patch.object(gitlab_utils, "get_gitlab_headers", return_value={}),
		):
			return gitlab_utils.get_user_email(987654321)

	def erpnext_user(self, email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": "Sync", "send_welcome_email": 0}
		).insert(ignore_permissions=True)

	def test_email_comes_from_the_erpnext_user_when_gitlab_hides_it(self):
		# GitLab shows e-mail addresses only to an administrator's token (#2511)
		self.erpnext_user("sync-2511.dev_one@example.com")
		self.erpnext_user("sync-2511.devxone@example.com")  # "_" is no wildcard

		self.assertEqual(
			self.user_email({"username": "Sync-2511.dev_one", "public_email": None}),
			"sync-2511.dev_one@example.com",
		)
		self.assertIsNone(self.user_email({"username": "sync-2511.dev", "public_email": ""}))
		self.assertIsNone(self.user_email({}))

	def test_email_from_gitlab_wins_and_two_matches_are_none(self):
		self.erpnext_user("sync-2511.dev@example.com")
		user = {"username": "sync-2511.dev"}

		self.assertEqual(self.user_email({**user, "email": "other@example.com"}), "other@example.com")
		self.assertEqual(self.user_email(user), "sync-2511.dev@example.com")

		self.erpnext_user("sync-2511.dev@example.org")
		self.assertIsNone(self.user_email(user))

	def test_job_timeout_stops_the_merge_request_sync(self):
		with (
			patch.object(
				merge_requests, "sync_project_merge_requests", side_effect=JobTimeoutException("timed out")
			) as sync_project,
			patch.object(merge_requests.frappe, "log_error") as log_error,
		):
			with self.assertRaises(JobTimeoutException):
				merge_requests.sync_all_merge_requests()
		self.assertEqual(sync_project.call_count, 1)
		log_error.assert_not_called()

	# --- parents, 100 issues per GraphQL request (#2451) -----------------------------------------

	def test_parents_are_fetched_in_batches_of_100(self):
		def work_items(iids):
			nodes = []
			for iid in iids:
				parent = None
				if iid == "5":
					parent = {"iid": "1", "namespace": {"fullPath": "group/sync-test"}}
				elif iid == "120":
					# a parent in another project must not be linked to issue 7 of this one
					parent = {"iid": "7", "namespace": {"fullPath": "group/other"}}
				nodes.append({"iid": iid, "widgets": [{}, {"parent": parent}]})
			return {"data": {"project": {"workItems": {"nodes": nodes}}}}

		requests_sent = []

		def post(url, json=None, **kwargs):
			requests_sent.append(json["variables"])
			response = MagicMock()
			response.json.return_value = work_items(json["variables"]["iids"])
			return response

		with (
			patch.object(gitlab_utils.requests, "post", side_effect=post),
			patch.object(gitlab_utils, "get_decrypted_password", return_value="token"),
		):
			parents = _real_get_issue_parents("group/sync-test", range(1, 151))

		self.assertEqual(parents, {"5": "1"})
		self.assertEqual([len(v["iids"]) for v in requests_sent], [100, 50])
		self.assertEqual([v["first"] for v in requests_sent], [100, 50])
		self.assertEqual(requests_sent[1]["iids"][0], "101")

	def test_failed_parent_batch_is_logged_and_the_next_one_still_runs(self):
		calls = []

		def post(url, json=None, **kwargs):
			calls.append(json["variables"]["iids"])
			response = MagicMock()
			if len(calls) == 1:
				response.json.return_value = {"errors": [{"message": "boom"}]}
			else:
				response.json.return_value = {
					"data": {
						"project": {
							"workItems": {
								"nodes": [
									{
										"iid": "101",
										"widgets": [
											{"parent": {"iid": "1", "namespace": {"fullPath": "g/p"}}}
										],
									}
								]
							}
						}
					}
				}
			return response

		with (
			patch.object(gitlab_utils.requests, "post", side_effect=post),
			patch.object(gitlab_utils, "get_decrypted_password", return_value="token"),
			patch.object(gitlab_utils.frappe, "log_error") as log_error,
		):
			parents = _real_get_issue_parents("g/p", range(1, 102))

		self.assertEqual(len(calls), 2)
		self.assertEqual(parents, {"101": "1"})
		log_error.assert_called_once()

		with (
			patch.object(gitlab_utils.requests, "post", side_effect=JobTimeoutException("timed out")),
			patch.object(gitlab_utils, "get_decrypted_password", return_value="token"),
			self.assertRaises(JobTimeoutException),
		):
			_real_get_issue_parents("g/p", [1])
