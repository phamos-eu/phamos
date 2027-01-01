# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Phriend: clarifying questions before a report is sent."""

import json
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.phriend import api, clarify, question_feedback

DESK_USER = "phriend-clarify-desk@example.com"
CUSTOMER = "Phriend Clarify Test Customer"
CHAT = "phamos.phriend.clarify.llm.chat_json"


def desk_user():
	if not frappe.db.exists("User", DESK_USER):
		frappe.get_doc({"doctype": "User", "email": DESK_USER, "first_name": "Clarify", "user_type": "System User",
			"send_welcome_email": 0, "roles": [{"role": "System Manager"}]}).insert(ignore_permissions=True)
	return DESK_USER


class TestPhriendClarify(FrappeTestCase):
	def setUp(self):
		# an assignment mail or a queued job would commit the transaction (as in test_phriend)
		self.addCleanup(patch.stopall)
		for target in ("frappe.enqueue", "frappe.desk.form.assign_to.notify_assignment"):
			patch(target).start()
		frappe.set_user("Administrator")
		frappe.db.savepoint("phriend_clarify")
		self.set_settings(enabled=1, allowed_role="System Manager", target_url=None)
		frappe.set_user(desk_user())

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="phriend_clarify")
		frappe.clear_document_cache("Phriend Settings", "Phriend Settings")

	def set_settings(self, **values):
		frappe.db.set_single_value("Phriend Settings", values)
		frappe.clear_document_cache("Phriend Settings", "Phriend Settings")

	def ask(self, **kwargs):
		args = {"title": "Sales Invoice not working", "comment": "Save button not working", "report_type": "Bug",
			"route": "app/sales-invoice"}
		args.update(kwargs)
		return api.get_clarifying_questions(**args)

	def test_clean_questions_limits(self):
		raw = [{"text": f"Question {i}?", "options": ["A", "", "Other (please specify)", "Other", "B", "C", "D", "E"]} for i in range(5)]
		raw.insert(0, {"text": "  ", "options": ["X"]})
		raw.append("not a dict")
		cleaned = clarify.clean_questions(raw)
		self.assertEqual(len(cleaned), 3)
		self.assertEqual(cleaned[0], {"text": "Question 0?", "options": ["A", "B", "C", "D"]})
		self.assertEqual(clarify.clean_questions("nonsense"), [])
		long = clarify.clean_questions([{"text": "x" * 500, "options": ["y" * 500]}])
		self.assertEqual(len(long[0]["text"]), clarify.MAX_QUESTION)
		self.assertEqual(len(long[0]["options"][0]), clarify.MAX_OPTION)

	def builtin(self, report_type="Bug"):
		return clarify.builtin_questions(report_type)

	def test_returns_questions(self):
		questions = [{"text": "Where should the button be?", "options": ["Top right", "Below the table"]},
			{"text": "Which colour?", "options": ["Blue", "Grey"]}]
		with patch(CHAT, return_value=({"questions": questions}, "mistral-test")) as chat:
			result = self.ask(title="Add an export button", comment="I need a button", report_type="Improvement")
		self.assertEqual(result["questions"], questions)
		self.assertIn("Add an export button", chat.call_args.args[0])

	def test_always_at_least_two_questions(self):
		one = {"questions": [{"text": "Which colour?", "options": ["Blue"]}]}
		for answer in (one, {"questions": []}, {"questions": "junk"}, ["junk"]):
			with patch(CHAT, return_value=(answer, "mistral-test")):
				self.assertIn(len(self.ask()["questions"]), (2, 3))
		for report_type in ("Bug", "Improvement", "Question", "Other"):
			self.assertIn(len(self.builtin(report_type)), (2, 3))

	def test_boot_says_whether_the_step_exists(self):
		from phamos.phriend.boot import phriend_boot

		self.assertEqual(phriend_boot()["features"]["clarifying_questions"], 1)
		frappe.set_user("Administrator")
		self.set_settings(target_url="https://other.example.com")
		frappe.set_user(DESK_USER)
		self.assertEqual(phriend_boot()["features"]["clarifying_questions"], 0)

	def test_no_questions_for_a_target_system_or_a_test_result(self):
		with patch(CHAT) as chat:
			self.assertEqual(self.ask(report_type="Test")["questions"], [])
			frappe.set_user("Administrator")
			self.set_settings(target_url="https://other.example.com")
			frappe.set_user(DESK_USER)
			self.assertEqual(self.ask()["questions"], [])
		chat.assert_not_called()

	def test_builtin_questions_without_the_model(self):
		with patch(CHAT) as chat:
			self.assertEqual(self.ask(title="", comment="")["questions"], self.builtin())
			self.assertEqual(self.ask(use_ai=0)["questions"], self.builtin())
		chat.assert_not_called()
		with patch(CHAT, side_effect=Exception("Mistral down")):
			self.assertEqual(self.ask()["questions"], self.builtin())

	def test_a_new_field_gets_field_questions_without_the_model(self):
		with patch(CHAT) as chat:
			questions = self.ask(title='Add new custom field "Register No"', comment="In the sales invoice doctype",
				report_type="Improvement", use_ai=0)["questions"]
		chat.assert_not_called()
		self.assertEqual(questions, clarify.builtin_questions("Improvement", "field"))
		texts = " ".join(q["text"] for q in questions)
		self.assertIn("After which field", texts)
		self.assertIn("What kind of field", texts)
		self.assertNotIn("look like", texts)
		# a new button is no field
		button = self.ask(title="Add a print button", comment="", report_type="Improvement", use_ai=0)["questions"]
		self.assertEqual(button, self.builtin("Improvement"))

	def test_other_questions_think_again_and_fill_up(self):
		new = [{"text": "What do you see instead?", "options": ["Empty"]},
			{"text": "Where should the button be?", "options": ["Top"]},  # rejected: never asked again
			{"text": "Where exactly should the button be placed?", "options": ["Top"]},  # nor in other words
			{"text": "Did it work before?", "options": ["Yes"]}]
		with patch(CHAT, return_value=({"questions": new}, "mistral-test")) as chat:
			result = self.ask(keep=["Which ideas?"], rejected=json.dumps(["Where should the button be?", "Colour?"]))
		self.assertEqual([q["text"] for q in result["questions"]], ["What do you see instead?", "Did it work before?"])
		prompt = chat.call_args.args[0]
		self.assertIn("not relevant", prompt)
		self.assertIn("- Colour?", prompt)
		self.assertIn("Already asked, do not ask again:\n- Which ideas?", prompt)
		self.assertIn("Ask 2 new questions.", prompt)
		self.assertGreater(chat.call_args.kwargs["temperature"], 0)
		# the first questions are the same each time
		with patch(CHAT, return_value=({"questions": new}, "mistral-test")) as chat:
			self.ask()
		self.assertEqual(chat.call_args.kwargs["temperature"], 0)

	def test_built_in_questions_follow_the_chosen_type(self):
		builtin = [q["text"] for q in self.builtin("Improvement")]
		# the model read it as a fault, twice; the reporter chose Improvement: theirs counts
		answer = {"kind": "broken", "questions": [{"text": "What do you see in the list?", "options": ["Empty"]}]}
		with patch(CHAT, return_value=(answer, "mistral-test")):
			result = self.ask(report_type="Improvement", title="Add an export button", comment="")
		self.assertEqual([q["text"] for q in result["questions"]], builtin)

	def test_other_questions_without_the_model(self):
		pool = [q["text"] for q in clarify.question_pool("Bug")]
		builtin = pool[:3]
		with patch(CHAT, side_effect=Exception("Mistral down")):
			result = self.ask(rejected=[builtin[0]])
		self.assertEqual([q["text"] for q in result["questions"]], builtin[1:] + [pool[3]])
		with patch(CHAT, return_value=({"questions": []}, "mistral-test")):
			# all 3 not relevant: the next ones, not "no other questions"
			self.assertEqual([q["text"] for q in self.ask(rejected=builtin)["questions"]], pool[3:5])
			self.assertEqual(self.ask(keep=builtin)["questions"], [])
			self.assertEqual(self.ask(rejected=pool)["questions"], [])

	def test_the_chosen_type_counts(self):
		bug = {"kind": "broken", "questions": [{"text": "What happens when you click Refresh?", "options": ["Nothing"]}]}
		wish = {"kind": "new", "questions": [{"text": "Where should the new Refresh button be?", "options": ["Top right"]},
			{"text": "How is it different from the one in the sidebar?", "options": ["Same", "Also reloads the stats"]}]}
		args = {"title": "Add refresh button at the top", "comment": "In the developer action panel add refresh button",
			"report_type": "Improvement", "route": "dev-action-panel"}
		# the model took the wish for a fault: told again, and then it asks as for a wish
		with patch(CHAT, side_effect=[(bug, "m"), (wish, "m")]) as chat:
			result = self.ask(**args)["questions"]
		self.assertEqual(result, wish["questions"])
		self.assertIn("Kind: new (the reporter chose it", chat.call_args_list[0].args[0])
		self.assertIn("Again: kind is new", chat.call_args_list[1].args[0])
		# chosen Bug: a bug, also when the text reads like a wish
		with patch(CHAT, return_value=(bug, "m")) as chat:
			result = self.ask(**{**args, "report_type": "Bug"})["questions"]
		self.assertIn("Kind: broken", chat.call_args.args[0])
		self.assertEqual(chat.call_count, 1)
		self.assertEqual(result[0], bug["questions"][0])
		self.assertEqual(len(result), 3)  # filled up with the built-in questions of a bug

	def test_taking_something_away_gets_its_own_questions(self):
		with patch(CHAT) as chat:
			questions = self.ask(title="Remove this checkbox", comment="Remove this checkbox field from sales invoice",
				report_type="Improvement", use_ai=0)["questions"]
		chat.assert_not_called()
		texts = " ".join(q["text"] for q in questions)
		self.assertIn("removed completely or only hidden", texts)
		self.assertIn("values already saved", texts)
		self.assertNotIn("What kind of field", texts)
		self.assertNotIn("After which field", texts)
		# a bug about deleting is still a bug
		bug = self.ask(title="Delete not working", comment="", report_type="Bug", use_ai=0)["questions"]
		self.assertEqual(bug, self.builtin("Bug"))

	def test_gate_says_no_nothing_goes_to_the_model(self):
		for user in (DESK_USER, "Administrator"):
			frappe.set_user(user)
			for reason in ("customer_not_allowed", "sensitive_page"):
				with patch("phamos.phriend.clarify.model_allowed", return_value={"allowed": False, "reason": reason}), \
						patch(CHAT) as chat:
					self.assertEqual(self.ask()["questions"], self.builtin())
				chat.assert_not_called()

	def test_administrator_is_asked_by_the_model_too(self):
		# the gate doesn't trust an Issue owned by Administrator (e-mails are), but this is a login
		frappe.set_user("Administrator")
		with patch(CHAT, return_value=({"questions": []}, "mistral-test")) as chat:
			self.ask()
		chat.assert_called_once()

	def test_website_user_does_not_reach_the_model(self):
		with patch("phamos.phriend.clarify.is_desk_user", return_value=False), \
				patch("phamos.phriend.clarify.model_allowed", return_value={"allowed": False, "reason": "unknown_sender"}), \
				patch(CHAT) as chat:
			self.ask()
		chat.assert_not_called()

	def report(self, **kwargs):
		frappe.set_user("Administrator")
		name = api.create_report(title="Add a button", comment="I need a button", route="app/todo", **kwargs)["name"]
		return frappe.get_doc("Issue", name)

	def test_answers_go_to_the_issue_and_to_gitlab_as_given(self):
		answers = [{"q": "Where?", "a": "Below <b>All</b>"}, {"q": "Colour?", "a": ""}, {"q": "On click?", "a": "Opens\n/close it"}, "junk"]
		for raw in (answers, json.dumps(answers)):
			issue = self.report(validation=raw)
			self.assertIn("<li>Where? → <b>Below &lt;b&gt;All&lt;/b&gt;</b></li>", issue.description)
			self.assertNotIn("Colour?", issue.description)
			self.assertIn("## Validation\n\n- [ ] Where? → Below <b>All</b>\n- [ ] On click? → Opens /close it\n",
				api._issue_markdown(issue, ""))
			self.assertEqual(clarify.validation_of(issue.description), ["Where? → Below <b>All</b>", "On click? → Opens /close it"])

	def test_gitlab_gets_the_list_as_edited_on_the_issue(self):
		issue = self.report(validation=[{"q": "Colour?", "a": "Blue"}])
		# what the text editor saves: <ol> with data-list; a merged Issue has several lists
		issue.description = (
			'<div class="ql-editor read-mode"><p><strong>Validation</strong></p><ol><li data-list="bullet">'
			'<span class="ql-ui"></span>The button is green.</li></ol><p>Other</p><ul><li>not a point</li></ul>'
			"<p><b>Validation</b></p><ul><li>A click exports.</li></ul></div>"
		)
		self.assertEqual(clarify.validation_of(issue.description), ["The button is green.", "A click exports."])

	def test_skipped_questions_wait_on_the_issue(self):
		questions = [{"text": "What do you see instead?", "options": ["Empty"]}, {"text": "Did it work before?", "options": []}]
		issue = self.report(questions=json.dumps(questions))
		self.assertEqual(json.loads(issue.phriend_questions), questions)
		with patch(CHAT) as chat:
			self.assertEqual(api.get_validation_questions(issue.name)["questions"], questions)
		chat.assert_not_called()
		# answered: nothing waits, nothing is asked
		answered = self.report(questions=questions, validation=[{"q": "Colour?", "a": "Blue"}])
		self.assertFalse(answered.phriend_questions)
		self.assertEqual(api.get_validation_questions(answered.name)["questions"], [])

	def test_no_kept_questions_the_issue_gets_new_ones(self):
		issue = self.report()
		answer = {"kind": "broken", "questions": [{"text": "Which button does nothing?", "options": ["Save"]},
			{"text": "Did it work before?", "options": ["Yes"]}]}
		with patch(CHAT, return_value=(answer, "mistral-test")) as chat:
			self.assertEqual([q["text"] for q in api.get_validation_questions(issue.name)["questions"]],
				["Which button does nothing?", "Did it work before?"])
		self.assertIn("I need a button", chat.call_args.args[0])
		with patch("phamos.phriend.clarify.model_allowed", return_value={"allowed": False, "reason": "customer_not_allowed"}), \
				patch(CHAT) as chat:
			self.assertEqual(api.get_validation_questions(issue.name)["questions"], self.builtin("Bug"))
		chat.assert_not_called()

	def test_no_gitlab_issue_without_validation(self):
		issue = self.report()
		for answers in (None, [], [{"q": "Colour?", "a": " "}]):
			with self.assertRaises(frappe.ValidationError):
				api.create_gitlab_issue(issue.name, validation=answers)
		self.assertNotIn("Validation", frappe.db.get_value("Issue", issue.name, "description"))
		# the answers become the Validation before anything goes to GitLab
		with patch("phamos.phriend.api._gitlab_target", side_effect=frappe.ValidationError("no GitLab here")):
			with self.assertRaises(frappe.ValidationError):
				api.create_gitlab_issue(issue.name, validation=json.dumps([{"q": "Colour?", "a": "Blue"}]))
		description = frappe.db.get_value("Issue", issue.name, "description")
		self.assertIn("<li>Colour? → <b>Blue</b></li>", description)
		self.assertEqual(api.get_validation_questions(issue.name)["questions"], [])

	def test_issues_not_from_phriend_need_no_validation(self):
		frappe.set_user("Administrator")
		issue = frappe.get_doc({"doctype": "Issue", "subject": "From an e-mail", "raised_by": "someone@example.com"})
		issue.insert(ignore_permissions=True)
		self.assertEqual(api.get_validation_questions(issue.name)["questions"], [])

	def test_no_validation_no_block(self):
		issue = self.report()
		self.assertNotIn("Validation", issue.description)
		self.assertNotIn("## Validation", api._issue_markdown(issue, ""))

	# --------------------------------------------- learning from removed and answered questions

	def feedback_rows(self, issue):
		return frappe.get_all(question_feedback.DOCTYPE, filters={"issue": issue},
			fields=["question", "result", "page", "report_type"], order_by="question")

	def test_a_sent_report_keeps_its_question_feedback(self):
		frappe.set_user("Administrator")
		feedback = {"answered": ["Which colour?", "Which colour?"], "removed": ["Where should it be?", " "]}
		name = api.create_report(title="Add a button", route="app/todo", ref_doctype="ToDo", report_type="Improvement",
			question_feedback=feedback)["name"]
		self.assertEqual(self.feedback_rows(name), [
			{"question": "Where should it be?", "result": "Removed", "page": "ToDo", "report_type": "Improvement"},
			{"question": "Which colour?", "result": "Answered", "page": "ToDo", "report_type": "Improvement"},
		])
		# without questions, or with junk, nothing is kept and the report still goes through
		for junk in (None, "not json", {"removed": "nope"}):
			name = api.create_report(title="Add a button", route="app/todo", question_feedback=junk)["name"]
			self.assertEqual(self.feedback_rows(name), [])

	def test_a_desk_page_is_named_by_its_route(self):
		self.assertEqual(question_feedback.page_of("/app/developer-action-panel", None), "developer-action-panel")
		self.assertEqual(question_feedback.page_of("app/sales-invoice/SINV-1", "Sales Invoice"), "Sales Invoice")

	def test_the_model_is_told_the_feedback_of_the_same_page_and_type(self):
		frappe.set_user("Administrator")
		api.create_report(title="Broken", route="app/sales-invoice", ref_doctype="Sales Invoice", report_type="Bug",
			question_feedback={"answered": ["Which invoices are affected?"], "removed": ["Did it work before?"]})
		api.create_report(title="Wish", route="app/sales-invoice", ref_doctype="Sales Invoice", report_type="Improvement",
			question_feedback={"removed": ["What should it look like?"]})
		frappe.set_user(DESK_USER)
		with patch(CHAT, return_value=({"questions": []}, "mistral-test")) as chat:
			self.ask(ref_doctype="Sales Invoice")
		prompt = chat.call_args.args[0]
		self.assertIn("removed these questions as not helpful", prompt)
		self.assertIn("- Did it work before?", prompt)
		self.assertIn("good examples", prompt)
		self.assertIn("- Which invoices are affected?", prompt)
		self.assertNotIn("What should it look like?", prompt)  # another type
		with patch(CHAT, return_value=({"questions": []}, "mistral-test")) as chat:
			self.ask(route="app/todo", ref_doctype="ToDo")
		self.assertNotIn("not helpful", chat.call_args.args[0])  # another page

	def test_feedback_stays_when_its_issue_is_deleted(self):
		frappe.set_user("Administrator")
		name = api.create_report(title="Add a button", route="app/todo", question_feedback={"removed": ["Colour?"]})["name"]
		frappe.delete_doc("Issue", name, ignore_permissions=True, force=True)
		row = frappe.get_all(question_feedback.DOCTYPE, filters={"question": "Colour?"}, fields=["issue", "result"])
		self.assertEqual(row, [{"issue": None, "result": "Removed"}])
