
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.ai_agents import llm
from phamos.phriend import duplicates, setup


CHAT = "phamos.phriend.duplicates.llm.chat_json"


@patch("frappe.enqueue")
class TestPhriendDuplicates(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		setup.ensure_issue_fields()  # Merged Into, Reviewed Together With
		setup.ensure_merged_status()

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("phriend_duplicates")
		frappe.db.set_single_value("Phriend Settings", {"enabled": 1, "allowed_role": None})
		frappe.clear_document_cache("Phriend Settings", "Phriend Settings")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="phriend_duplicates")
		frappe.clear_document_cache("Phriend Settings", "Phriend Settings")

	def issue(self, title, phriend_type="Bug", status="Open", comment="", **fields):
		doc = frappe.get_doc(
			{
				"doctype": "Issue",
				"subject": f"[{phriend_type}] {title}" if phriend_type else title,
				"status": status,
				"phriend_type": phriend_type,
				"phriend_comment": comment,
				"phriend_reported_by_name": "Sara Khan",
				"phriend_ref_doctype": "Timesheet",
				**fields,
			}
		)
		doc.flags.ignore_mandatory = True
		return doc.insert(ignore_permissions=True).name

	def test_only_open_phriend_issues_are_compared(self, _enqueue):
		a = self.issue("Timesheet does not save", comment="<p>Nothing <b>happens</b></p>")
		b = self.issue("Save button greyed out on Timesheet")
		closed = self.issue("Old timesheet bug", status="Closed")
		project_work = self.issue("Customer asks for an invoice copy", phriend_type=None)
		with patch(
			CHAT,
			return_value=(
				{"groups": [{"kind": "same", "issues": [a, b], "title": "Save", "reason": "Both"}]},
				"m",
			),
		) as chat:
			result = duplicates.find_duplicates()
		prompt = chat.call_args.args[0]
		self.assertEqual(chat.call_args.kwargs["model"], duplicates.MODEL)
		self.assertIn(a, prompt)
		self.assertIn("Nothing happens", prompt)  # the comment, without its HTML
		self.assertNotIn("[Bug]", prompt)  # the title, without the type
		self.assertNotIn(closed, prompt)
		self.assertNotIn(project_work, prompt)
		self.assertEqual(len(result["groups"]), 1)
		group = result["groups"][0]
		self.assertEqual(group["kind"], "same")
		self.assertEqual([row["name"] for row in group["issues"]], [a, b])
		self.assertEqual(group["issues"][0]["title"], "Timesheet does not save")
		self.assertEqual(group["issues"][0]["reported_by"], "Sara Khan")

	def test_the_answer_is_checked(self, _enqueue):
		a, b, c = (self.issue(f"Report {i}") for i in range(3))
		rows = [frappe._dict(name=name) for name in (a, b, c)]
		answer = {
			"groups": [
				{"kind": "contradicting", "issues": [b, c], "title": "x" * 500, "reason": "Opposite"},
				{"kind": "same", "issues": [a, "ISS-NOT-GIVEN", a, b]},  # b is taken, a alone: dropped
				{"kind": "related", "issues": [a, c]},  # unknown kind
				{"kind": "same", "issues": [a]},  # one Issue is no group
				"not a group",
			]
		}
		groups = duplicates.clean_groups(answer, rows)
		self.assertEqual(len(groups), 1)
		self.assertEqual(groups[0]["kind"], "contradicting")
		self.assertEqual(groups[0]["issues"], [b, c])
		self.assertEqual(len(groups[0]["title"]), 120)
		self.assertEqual(duplicates.clean_groups({}, rows), [])
		self.assertEqual(duplicates.clean_groups(None, rows), [])

	def test_same_groups_come_first(self, _enqueue):
		a, b, c, d = (self.issue(f"Report {i}") for i in range(4))
		rows = [frappe._dict(name=name) for name in (a, b, c, d)]
		answer = {"groups": [{"kind": "contradicting", "issues": [a, b]}, {"kind": "same", "issues": [c, d]}]}
		self.assertEqual(
			[g["kind"] for g in duplicates.clean_groups(answer, rows)], ["same", "contradicting"]
		)

	def test_unchanged_issues_are_not_sent_twice(self, _enqueue):
		self.issue("Timesheet does not save")
		self.issue("Save button greyed out on Timesheet")
		with patch(CHAT, return_value=({"groups": []}, "m")) as chat:
			duplicates.find_duplicates()
			duplicates.find_duplicates()
		self.assertEqual(chat.call_count, 1)

	def test_without_the_ai_set_up(self, _enqueue):
		self.issue("Timesheet does not save")
		self.issue("Save button greyed out on Timesheet")
		with patch(CHAT, side_effect=llm.LLMNotConfigured("no key")):
			with self.assertRaises(frappe.ValidationError) as caught:
				duplicates.find_duplicates()
		self.assertIn("Mistral API key", str(caught.exception))

	def test_a_failing_call_is_logged(self, _enqueue):
		self.issue("Timesheet does not save")
		self.issue("Save button greyed out on Timesheet")
		with (
			patch(CHAT, side_effect=Exception("Mistral chat failed (500)")),
			patch("frappe.log_error") as log,
		):
			with self.assertRaises(frappe.ValidationError):
				duplicates.find_duplicates()
		log.assert_called_once()

	def test_nothing_to_compare(self, _enqueue):
		with patch.object(duplicates, "open_phriend_issues", return_value=[]), patch(CHAT) as chat:
			result = duplicates.find_duplicates()
		chat.assert_not_called()
		self.assertEqual(result, {"checked": 0, "capped": False, "groups": []})

	def test_phriend_switched_off(self, _enqueue):
		frappe.db.set_single_value("Phriend Settings", "enabled", 0)
		frappe.clear_document_cache("Phriend Settings", "Phriend Settings")
		with patch(CHAT) as chat, self.assertRaises(frappe.PermissionError):
			duplicates.find_duplicates()
		chat.assert_not_called()

	def test_only_the_newest_are_compared(self, _enqueue):
		rows = [
			frappe._dict(
				name=f"ISS-{i}", subject="x", phriend_type="Bug", modified=i, creation=None, status="Open"
			)
			for i in range(duplicates.MAX_ISSUES + 1)
		]
		with (
			patch.object(duplicates, "open_phriend_issues", return_value=rows),
			patch(CHAT, return_value=({"groups": []}, "m")) as chat,
		):
			result = duplicates.find_duplicates()
		self.assertEqual((result["checked"], result["capped"]), (duplicates.MAX_ISSUES, True))
		self.assertNotIn(f"ISS-{duplicates.MAX_ISSUES}", chat.call_args.args[0])

	# ------------------------------------------------------------ decisions

	def test_reviewed_issues_are_not_suggested_together_again(self, _enqueue):
		a, b, c = (self.issue(f"Report {i}") for i in range(3))
		duplicates.mark_not_duplicates([a, b])
		self.assertEqual(frappe.db.get_value("Issue", a, "phriend_reviewed_with"), b)
		answer = {"groups": [{"kind": "same", "issues": [a, b, c], "title": "t"}]}
		with patch(CHAT, return_value=(answer, "m")):
			groups = duplicates.find_duplicates()["groups"]
		mine = [g for g in groups if a in [r["name"] for r in g["issues"]]]
		# a stays with c; b was reviewed with a and goes
		self.assertEqual([r["name"] for r in mine[0]["issues"]], [a, c])

	def test_merge_keeps_one_and_closes_the_others(self, _enqueue):
		a = self.issue("Timesheet does not save", phriend_reported_by="Administrator")
		b = self.issue("Save button greyed out", phriend_reported_by="Guest")
		gitlab = frappe.get_doc(
			{"doctype": "GitLab Issue", "issue_id": "881", "title": "Save", "issue": b, "state": "opened"}
		)
		gitlab.flags.ignore_mandatory = True
		gitlab.insert(ignore_permissions=True)
		frappe.db.set_value("Issue", b, "gitlab_issue_url", "https://git.example.com/p/-/issues/881")
		with patch(
			"frappe.desk.doctype.notification_log.notification_log.enqueue_create_notification"
		) as tell:
			result = duplicates.merge_issues([a, b], keep=a)
		self.assertEqual(result, {"name": a, "merged": [b]})
		self.assertEqual(frappe.db.get_value("Issue", b, ["status", "phriend_merged_into"]), ("Merged", a))
		self.assertEqual(frappe.db.get_value("Issue", a, "status"), "Open")
		# the GitLab issue now belongs to the one kept
		self.assertEqual(frappe.db.get_value("GitLab Issue", gitlab.name, "issue"), a)
		self.assertEqual(
			frappe.db.get_value("Issue", a, "gitlab_issue_url"), "https://git.example.com/p/-/issues/881"
		)
		self.assertTrue(
			frappe.db.exists("Comment", {"reference_name": b, "content": ["like", f"%Merged into%{a}%"]})
		)
		# Guest is told; the merger (Administrator) is not told about their own merge
		tell.assert_called_once()
		self.assertEqual(tell.call_args.args[0], "Guest")
		self.assertEqual(tell.call_args.args[1]["document_name"], a)

	def test_merged_is_an_issue_status(self, _enqueue):
		setup.ensure_merged_status()  # a second run adds nothing
		options = frappe.get_meta("Issue").get_field("status").options.split("\n")
		self.assertEqual(options.count("Merged"), 1)
		self.assertEqual(options[:5], ["Open", "Replied", "On Hold", "Resolved", "Closed"])
		self.assertEqual(
			frappe.db.get_value("Property Setter", {"doc_type": "Issue", "field_name": "status", "property": "options"}, "module"),
			"Phriend",
		)

	def test_merge_into_a_new_issue(self, _enqueue):
		a = self.issue("Timesheet does not save", comment="Nothing happens", priority="Low")
		b = self.issue("Zeiterfassung speichert nicht", comment="Passiert nichts", priority="High")
		result = duplicates.merge_issues([a, b], title="Timesheet cannot be saved")
		self.assertEqual(sorted(result["merged"]), sorted([a, b]))
		new = frappe.get_doc("Issue", result["name"])
		self.assertEqual(new.subject, "[Bug] Timesheet cannot be saved")
		self.assertEqual((new.status, new.phriend_type, new.priority), ("Open", "Bug", "High"))
		self.assertEqual(new.phriend_ref_doctype, "Timesheet")  # the same for all
		self.assertIn(a, new.description)
		self.assertIn("Passiert nichts", new.phriend_comment)
		for name in (a, b):
			self.assertEqual(frappe.db.get_value("Issue", name, "phriend_merged_into"), new.name)

	def test_what_cannot_be_merged(self, _enqueue):
		a = self.issue("Report a")
		b = self.issue("Report b")
		closed = self.issue("Closed one", status="Closed")
		merged = self.issue("Merged one", status="Merged")
		project_work = self.issue("Not from Phriend", phriend_type=None)
		with self.assertRaises(frappe.ValidationError):
			duplicates.merge_issues([a])  # one is no merge
		with self.assertRaises(frappe.ValidationError):
			duplicates.merge_issues([a, closed], keep=a)
		with self.assertRaises(frappe.ValidationError):
			duplicates.merge_issues([a, merged], keep=a)  # already merged once
		with self.assertRaises(frappe.ValidationError):
			duplicates.merge_issues([a, project_work], keep=a)
		with self.assertRaises(frappe.ValidationError):
			duplicates.merge_issues([a, b], keep=closed)  # keep must be one of them
		self.assertEqual(frappe.db.get_value("Issue", b, "status"), "Open")

	def test_merge_needs_write_permission(self, _enqueue):
		a = self.issue("Report a")
		b = self.issue("Report b")
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			duplicates.merge_issues([a, b], keep=a)

	def test_send_for_review(self, _enqueue):
		a = self.issue("Make Project mandatory on Task", phriend_type="Improvement")
		b = self.issue("Remove the Project field from Task", phriend_type="Improvement")
		frappe.db.set_single_value("Phriend Settings", "assign_to", "Administrator")
		frappe.clear_document_cache("Phriend Settings", "Phriend Settings")
		result = duplicates.request_review([a, b], reason="One wants it required, one removed.")
		self.assertEqual(result, {"assigned_to": "Administrator"})
		comment = frappe.db.get_value("Comment", {"reference_name": a, "comment_type": "Comment"}, "content")
		self.assertIn(b, comment)
		self.assertIn("One wants it required", comment)
		self.assertTrue(
			frappe.db.exists("ToDo", {"reference_name": a, "allocated_to": "Administrator", "status": "Open"})
		)
		self.assertEqual(frappe.db.get_value("Issue", b, "phriend_reviewed_with"), a)
