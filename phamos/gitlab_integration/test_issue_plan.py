# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The implementation plan label starts a draft that begins with the summary."""

import importlib.util
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from frappe.tests.utils import FrappeTestCase

from phamos.gitlab_integration import issue_plan


def _ci_script():
    path = Path(__file__).resolve().parents[2] / ".gitlab" / "ai_issue_plan.py"
    spec = importlib.util.spec_from_file_location("ai_issue_plan", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GITLAB = "https://git.example.test"
PROJECT = "https://git.example.test/phamos/phamos"


def _label(title):
    return {"title": title}


def _issue(**kwargs):
    data = {
        "iid": 7,
        "title": "Save button does nothing",
        "description": "Clicking save does nothing",
        "web_url": f"{PROJECT}/-/issues/7",
        "labels": ["implementation plan", "phriend", "ready for bot"],
    }
    data.update(kwargs)
    return data


class TestIssuePlan(FrappeTestCase):
    def test_only_a_newly_added_plan_label_is_queued(self):
        payload = {
            "object_attributes": {"action": "update", "iid": 7},
            "project": {"path_with_namespace": "phamos/phamos", "default_branch": "develop"},
            "changes": {
                "labels": {
                    "previous": [_label("Doing")],
                    "current": [_label("Doing"), _label("workflow::implementation plan")],
                }
            },
        }
        with (
            patch("frappe.db.get_single_value", return_value="phamos/phamos"),
            patch("frappe.enqueue") as enqueue,
        ):
            issue_plan.enqueue_issue_plan(
                payload, ["Doing", "workflow::implementation plan", "phriend", "ready for bot"], 42,
            )
        enqueue.assert_called_once()
        self.assertEqual(
            enqueue.call_args.kwargs["issue_iid"],
            "7",
        )

        with (
            patch("frappe.db.get_single_value", return_value="phamos/phamos"),
            patch("frappe.enqueue") as enqueue,
        ):
            issue_plan.enqueue_issue_plan(
                {
                    "object_attributes": {"action": "update", "iid": 7},
                    "project": {"path_with_namespace": "phamos/phamos", "default_branch": "develop"},
                    "changes": {
                        "labels": {
                            "previous": [_label("implementation plan")],
                            "current": [_label("implementation plan"), _label("bug")],
                        }
                    },
                },
                ["implementation plan", "bug"],
                42,
            )
        enqueue.assert_not_called()

    def test_a_plan_without_phriend_does_not_start_a_pipeline(self):
        payload = {
            "object_attributes": {"action": "open", "iid": 7},
            "project": {"path_with_namespace": "phamos/phamos", "default_branch": "develop"},
        }
        with (
            patch("frappe.db.get_single_value", return_value="phamos/phamos"),
            patch("frappe.enqueue") as enqueue,
        ):
            issue_plan.enqueue_issue_plan(payload, ["implementation plan"], 42)
        enqueue.assert_not_called()

        with (
            patch("frappe.db.get_single_value", return_value="phamos/phamos"),
            patch("frappe.enqueue") as enqueue,
        ):
            issue_plan.enqueue_issue_plan(payload, ["implementation plan", "phriend"], 42)
        enqueue.assert_not_called()

    def test_a_different_project_does_not_start_a_pipeline(self):
        payload = {
            "object_attributes": {"action": "open", "iid": 7},
            "project": {"path_with_namespace": "customer/app", "default_branch": "main"},
        }
        with (
            patch("frappe.db.get_single_value", return_value="phamos/phamos"),
            patch("frappe.enqueue") as enqueue,
        ):
            issue_plan.enqueue_issue_plan(payload, ["implementation plan", "phriend", "ready for bot"], 99)
        enqueue.assert_not_called()

    def test_the_pipeline_is_started_with_the_plan_label(self):
        settings = MagicMock(gitlab_url=GITLAB + "/")
        response = MagicMock(status_code=201, text="")
        with (
            patch.object(issue_plan, "_access_token", return_value="glpat-test"),
            patch("frappe.get_single", return_value=settings),
            patch.object(issue_plan.requests, "post", return_value=response) as post,
        ):
            issue_plan.trigger_plan_pipeline("42", "7", "develop")
        post.assert_called_once_with(
            f"{GITLAB}/api/v4/projects/42/pipeline",
            headers={"PRIVATE-TOKEN": "glpat-test"},
            json={
                "ref": "develop",
                "variables": [
                    {"key": "AI_ISSUE_IID", "value": "7"},
                    {"key": "AI_ISSUE_LABEL", "value": "implementation plan"},
                ],
            },
            timeout=30,
        )

    def test_a_reply_queues_the_next_step_and_a_bot_note_does_not(self):
        payload = {
            "object_attributes": {
                "noteable_type": "Issue",
                "system": False,
                "note": "Use the Sales Invoice.",
            },
            "issue": {"iid": 7, "labels": [_label("implementation plan"), _label("phriend"), _label("ready for bot")]},
            "project": {"id": 42, "path_with_namespace": "phamos/phamos", "default_branch": "develop"},
        }
        with (
            patch("frappe.db.get_single_value", return_value="phamos/phamos"),
            patch("frappe.enqueue") as enqueue,
        ):
            issue_plan.enqueue_plan_from_note(payload)
        enqueue.assert_called_once()

        payload["object_attributes"]["note"] = "<!-- phamos-ai-issue-plan turn=1 kind=question reply=0 -->"
        with (
            patch("frappe.db.get_single_value", return_value="phamos/phamos"),
            patch("frappe.enqueue") as enqueue,
        ):
            issue_plan.enqueue_plan_from_note(payload)
        enqueue.assert_not_called()

        payload["object_attributes"]["note"] = "A comment on a bug."
        payload["issue"]["labels"] = [_label("bug")]
        with (
            patch("frappe.db.get_single_value", return_value="phamos/phamos"),
            patch("frappe.enqueue") as enqueue,
        ):
            issue_plan.enqueue_plan_from_note(payload)
        enqueue.assert_not_called()

    def test_a_second_run_waits_while_a_plan_is_being_written(self):
        script = _ci_script()
        notes = []
        updates = []

        class FakeGitLab:
            server = GITLAB

            def get(self, path, **params):
                if path.endswith("/discussions"):
                    return []
                return list(notes)

            def download(self, url):
                return None

            def post(self, path, payload):
                note = {
                    "id": len(notes) + 1,
                    "body": payload["body"],
                    "system": False,
                    "created_at": "2099-01-01T00:00:00Z",
                }
                notes.append(note)
                return note

            def put(self, path, payload):
                updates.append(payload["body"])
                notes[0]["body"] = payload["body"]

            def request(self, method, path):
                return None

        calls = []
        gitlab = FakeGitLab()

        def planner(title, description, thread, images, code, previous_kind, questions):
            calls.append(1)
            if len(calls) == 1:
                self.assertFalse(script.plan_issue(gitlab, _issue()))
            return "summary", "## 1. Summary\n\nOne plan."

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_planner", side_effect=planner),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.plan_issue(gitlab, _issue())

        self.assertTrue(posted)
        self.assertEqual(calls, [1])
        self.assertEqual(len(notes), 1)
        self.assertIn("## 1. Summary", notes[0]["body"])
        self.assertIn("One plan.", updates[0])
        self.assertNotIn("kind=writing", notes[0]["body"])

    def test_the_first_comment_is_the_plan_and_keeps_the_label(self):
        script = _ci_script()
        posts = []
        label_updates = []

        class FakeGitLab:
            server = GITLAB

            def get(self, path, **params):
                return []

            def download(self, url):
                return None

            def post(self, path, payload):
                posts.append(payload["body"])

            def put(self, path, payload):
                label_updates.append(payload)

        def planner(title, description, thread, images, code, previous_kind, questions):
            self.assertIsNone(previous_kind)
            return "plan", "What the code already shows\n\n## 1. Summary\n\nShip the whole feature."

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_planner", side_effect=planner),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.plan_issue(FakeGitLab(), _issue())

        self.assertTrue(posted)
        self.assertEqual(label_updates, [])
        self.assertIn("kind=summary", posts[-1])
        self.assertIn("reply=0", posts[-1])
        self.assertIn("## 1. Summary", posts[-1])
        self.assertIn("Ship the whole feature.", posts[-1])
        self.assertNotIn("What the code already shows", posts[-1])
        self.assertNotIn("kind=plan", posts[-1])

    def test_a_run_with_no_reply_does_not_ask_again(self):
        script = _ci_script()
        question = script.comment_body(1, "question", "0", "Which doctype? I recommend Sales Invoice.")
        calls = []

        class FakeGitLab:
            server = GITLAB

            def get(self, path, **params):
                return [{"id": 3, "body": question, "system": False}]

            def download(self, url):
                return None

            def post(self, path, payload):
                raise AssertionError("posted while waiting")

            def put(self, path, payload):
                raise AssertionError("labels changed while waiting")

        with patch.object(script, "call_planner", side_effect=lambda *args: calls.append(args)):
            posted = script.plan_issue(FakeGitLab(), _issue())
        self.assertFalse(posted)
        self.assertEqual(calls, [])

    def test_a_reply_updates_the_plan(self):
        script = _ci_script()
        summary = script.comment_body(1, "summary", "0", "## 1. Summary\n\nWhich doctype? I recommend Sales Invoice.")
        notes = [
            {"id": 3, "body": summary, "system": False},
            {"id": 4, "body": "Sales Invoice.", "system": False, "author": {"username": "sonali"}},
        ]
        posts = []

        class FakeGitLab:
            server = GITLAB

            def get(self, path, **params):
                return list(notes)

            def download(self, url):
                return None

            def post(self, path, payload):
                posts.append(payload["body"])

            def put(self, path, payload):
                raise AssertionError("labels changed before approval")

        def planner(title, description, thread, images, code, previous_kind, questions):
            self.assertEqual(previous_kind, "summary")
            self.assertIn("Sales Invoice.", thread)
            return "summary", "## 1. Summary\n\nShould it run on submit? I recommend yes."

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_planner", side_effect=planner),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.plan_issue(FakeGitLab(), _issue())
        self.assertTrue(posted)
        self.assertIn("kind=summary", posts[-1])
        self.assertIn("reply=4", posts[-1])
        self.assertIn("Should it run on submit?", posts[-1])

    def test_a_reply_in_the_plan_thread_updates_the_plan(self):
        script = _ci_script()
        summary = script.comment_body(1, "summary", "0", "## 1. Summary\n\nPick a bucket.")
        reply = "Recommendation: A. Charts from different periods stay comparable."
        posts = []

        class FakeGitLab:
            server = GITLAB

            def get(self, path, **params):
                if path.endswith("/discussions"):
                    return [{
                        "id": "thread-1",
                        "notes": [
                            {"id": 3, "body": summary, "system": False, "created_at": "2026-12-01T18:00:00Z"},
                            {
                                "id": 4,
                                "body": reply,
                                "system": False,
                                "created_at": "2026-12-01T18:06:00Z",
                                "author": {"username": "sonali"},
                            },
                        ],
                    }]
                return [{
                    "id": 3,
                    "body": summary,
                    "system": False,
                    "created_at": "2026-12-01T18:00:00Z",
                }]

            def download(self, url):
                return None

            def post(self, path, payload):
                posts.append((path, payload["body"]))

            def put(self, path, payload):
                raise AssertionError("labels changed before approval")

        def planner(title, description, thread, images, code, previous_kind, questions):
            self.assertIn("Recommendation: A", thread)
            self.assertIn("drop that decision from Decisions to make", thread)
            return "summary", "## 1. Summary\n\nFixed buckets, as replied."

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_planner", side_effect=planner),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.plan_issue(FakeGitLab(), _issue())
        self.assertTrue(posted)
        self.assertEqual(posts[-1][0], "/issues/7/discussions/thread-1/notes")
        self.assertIn("kind=summary", posts[-1][1])
        self.assertIn("reply=4", posts[-1][1])
        self.assertIn("Fixed buckets, as replied.", posts[-1][1])

    def test_approving_the_summary_only_swaps_the_label(self):
        script = _ci_script()
        summary = script.comment_body(
            2,
            "summary",
            "4",
            "## Requirements\n\n- R1: Save the form.\n\n## Implementation plan\n\n- Update the save handler.",
        )
        notes = [
            {"id": 5, "body": summary, "system": False},
            {"id": 6, "body": "approved", "system": False},
        ]
        posts = []
        label_updates = []

        class FakeGitLab:
            server = GITLAB

            def get(self, path, **params):
                return list(notes)

            def download(self, url):
                return None

            def post(self, path, payload):
                posts.append(payload["body"])

            def put(self, path, payload):
                label_updates.append(payload)

        with patch.object(script, "call_planner", side_effect=AssertionError("planner ran after approval")):
            posted = script.plan_issue(FakeGitLab(), _issue())
        self.assertFalse(posted)
        self.assertEqual(posts, [])
        self.assertEqual(label_updates, [{
            "add_labels": "plan-drafted",
            "remove_labels": "implementation plan",
        }])

    def test_messages_after_approval_rewrite_the_plan_on_the_same_thread(self):
        script = _ci_script()
        summary = script.comment_body(2, "summary", "0", "## 1. Summary\n\nShow hours per ticket.")
        failed = (
            "<!-- phamos-ai-issue-implement kind=failed mr= -->\n"
            "The Touch time function was not in the excerpts.\n"
        )
        notes = [
            {"id": 1, "body": "Keep the first requirement about closed tickets.", "system": False},
        ]
        notes.extend(
            {"id": index, "body": f"Older note {index}.", "system": False}
            for index in range(2, 14)
        )
        notes.append({"id": 14, "body": summary, "system": False, "created_at": "2026-12-06T10:00:00Z"})
        notes.append({
            "id": 15,
            "body": "approved",
            "system": False,
            "created_at": "2026-12-06T10:05:00Z",
            "author": {"username": "sonali"},
        })
        notes.append({
            "id": 16,
            "body": failed,
            "system": False,
            "created_at": "2026-12-06T10:20:00Z",
            "author": {"username": "project_3_bot"},
        })
        posts = []

        class FakeGitLab:
            server = GITLAB

            def get(self, path, **params):
                if path.endswith("/discussions"):
                    return [
                        {
                            "id": "thread-plan",
                            "notes": [notes[-3], notes[-2]],
                        },
                        {
                            "id": "thread-fail",
                            "notes": [notes[-1]],
                        },
                    ]
                return list(notes)

            def download(self, url):
                return None

            def post(self, path, payload):
                posts.append((path, payload["body"]))

            def put(self, path, payload):
                raise AssertionError("label changed before the rewritten plan")

        def planner(title, description, thread, images, code, previous_kind, questions):
            self.assertIn("Keep the first requirement about closed tickets.", thread)
            self.assertIn("The Touch time function was not in the excerpts.", thread)
            self.assertIn("Implement:", thread)
            return "summary", "## 1. Summary\n\nReuse the Touch time query."

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_planner", side_effect=planner),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.plan_issue(FakeGitLab(), _issue())

        self.assertTrue(posted)
        self.assertEqual(posts[-1][0], "/issues/7/discussions/thread-fail/notes")
        self.assertNotIn("thread-plan", posts[-1][0])
        self.assertIn("Reuse the Touch time query.", posts[-1][1])

    def test_approved_before_a_summary_does_not_close_the_plan(self):
        script = _ci_script()
        question = script.comment_body(1, "question", "0", "Which doctype?")
        notes = [
            {"id": 3, "body": question, "system": False},
            {"id": 4, "body": "approved", "system": False},
        ]
        posts = []

        class FakeGitLab:
            server = GITLAB

            def get(self, path, **params):
                return list(notes)

            def download(self, url):
                return None

            def post(self, path, payload):
                posts.append(payload["body"])

            def put(self, path, payload):
                raise AssertionError("labels changed before a summary")

        def planner(*args):
            return "summary", "## Requirements\n\n- R1: Save.\n\n## Implementation plan\n\n- One change."

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_planner", side_effect=planner),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script.analysis()._SOURCE_CACHE = None
            script.plan_issue(FakeGitLab(), _issue())
        self.assertIn("kind=summary", posts[-1])
        self.assertNotIn("kind=plan", posts[-1])

    def test_poll_skips_an_issue_that_is_waiting(self):
        script = _ci_script()
        question = script.comment_body(1, "question", "0", "Which doctype?")
        waiting = _issue(iid=8)
        fresh = _issue(iid=9)
        another = _issue(iid=10)
        posts = []
        seen = {}

        class FakeGitLab:
            server = GITLAB

            def get(self, path, **params):
                if path == "/issues":
                    seen["labels"] = params.get("labels")
                    return [waiting, fresh, another]
                iid = path.split("/")[2]
                if iid == "8":
                    return [{"id": 1, "body": question, "system": False}]
                return []

            def download(self, url):
                return None

            def post(self, path, payload):
                posts.append(path)

            def put(self, path, payload):
                return None

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_planner", return_value=("summary", "## 1. Summary\n\nOne plan.")),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "AI_ISSUE_POLL_LIMIT": "1"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            script.poll(FakeGitLab())
        self.assertEqual(seen["labels"], "implementation plan,phriend,ready for bot")
        self.assertEqual(posts[-1], "/issues/9/notes")

    def test_planning_sends_matching_repository_code(self):
        script = _ci_script()
        seen = {}

        def planner(title, description, thread, images, code, previous_kind, questions):
            seen["code"] = code
            return "question", "Created from the action panel?"

        class FakeGitLab:
            server = GITLAB

            def get(self, path, **params):
                return []

            def download(self, url):
                return None

            def post(self, path, payload):
                return None

            def put(self, path, payload):
                return None

        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "phamos"))
            with open(os.path.join(root, "phamos", "timesheet_record.py"), "w", encoding="utf-8") as handle:
                handle.write("def create_timesheet_record_from_action_panel():\n    return 'created'\n")
            script.analysis()._SOURCE_CACHE = None
            with (
                patch.object(script, "call_planner", side_effect=planner),
                patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
            ):
                script.plan_issue(FakeGitLab(), _issue(
                    title="Timesheet record",
                    description="How is a timesheet record created from the action panel?",
                ))
        self.assertIn("phamos/timesheet_record.py", seen["code"])
        self.assertIn("create_timesheet_record_from_action_panel", seen["code"])

    def test_a_later_function_definition_is_sent_with_the_plan(self):
        script = _ci_script()
        filler = "touch_time_days = 1\n" * 30
        source = filler + "def _build_touch_time_kpis(from_date, to_date, projects, issue_scope='both'):\n    return {'filtered': 1}\n"
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "phamos"))
            with open(os.path.join(root, "phamos", "dashboard.py"), "w", encoding="utf-8") as handle:
                handle.write(source)
            script.analysis()._SOURCE_CACHE = None
            text, count = script.analysis().definition_snippets(
                ["touch", "time"], root, file_limit=4, char_limit=4000,
            )
        self.assertEqual(count, 1)
        self.assertIn("def _build_touch_time_kpis", text)
        self.assertIn("phamos/dashboard.py", text)

    def test_parse_and_approval(self):
        script = _ci_script()
        self.assertEqual(
            script.parse_turn('Sure\n{"kind":"summary","body":"## Requirements\\n\\n- R1"}'),
            ("summary", "## Requirements\n\n- R1"),
        )
        self.assertEqual(
            script.parse_turn("kind: summary\n\n## Requirements\n\n- R1"),
            ("summary", "## Requirements\n\n- R1"),
        )
        self.assertEqual(
            script.parse_turn("## 1. Summary\n\nWe add a chart."),
            ("summary", "## 1. Summary\n\nWe add a chart."),
        )
        earlier = (
            "What the code already shows\n\nThe dashboard has cards.\n\n"
            "Reply on this task. Your answer is the decision.\n\n"
            "1. Summary\nWe want to add a chart.\n"
        )
        self.assertEqual(
            script.parse_turn(earlier),
            ("summary", "1. Summary\nWe want to add a chart."),
        )
        self.assertEqual(
            script.parse_turn(
                "kind: summary\n\nWhat the code already shows\n\n## 1. Summary\nWe add a chart.\n"
            ),
            ("summary", "## 1. Summary\nWe add a chart."),
        )
        self.assertEqual(script.parse_turn("Which doctype? I recommend Sales Invoice."), (
            "question",
            "Which doctype? I recommend Sales Invoice.",
        ))
        self.assertIsNone(script.parse_turn("   "))
        self.assertTrue(script.accepts_summary("Approved."))
        self.assertFalse(script.accepts_summary("approved, but change the permission"))
        self.assertEqual(script.gate_kind("plan", None, 0), "summary")
        self.assertEqual(script.gate_kind("question", "question", 0), "summary")

    def test_the_plan_prompt_uses_the_consultant_and_developer(self):
        script = _ci_script()
        text = script.system_prompt()
        self.assertIn("# Senior Functional Consultant", text)
        self.assertNotIn("# Functional Manager", text)
        self.assertIn("# Senior Developer", text)
        self.assertIn("kind: summary", text)
        self.assertIn("Do not write a comment that is only a question", text)
        self.assertIn("## 1. Summary", text)
        self.assertIn("## 2. What we will do", text)
        self.assertIn("## 3. Which files we change", text)
        self.assertIn("## 4. Decisions to make", text)
        self.assertNotIn("kind: question —", text)
        self.assertIn("### What it will look like", text)
        self.assertIn("person on this task", text)
        self.assertIn("decides these by replying here", text)
        self.assertIn("everyday words", text)
        self.assertIn("Do not write a finding, an earlier comment, or a question before it", text)
        self.assertIn("Files to change:", text)
        self.assertIn("a screen change", text)
        self.assertIn("Do not invent columns or a path", text)
        self.assertIn("Do not write that a later job must find the file", text)
        self.assertIn("A missing page file for a screen change is still waiting", text)
        self.assertIn("section 4 asks which file it is", text)
        self.assertIn("smallest change that still delivers section 2", text)
        self.assertIn("one new implementation file", text)
        self.assertIn("one new test file", text)
        self.assertIn("one short insertion", text)
        self.assertIn("detailed enough to build without guessing", text)
        self.assertIn("what it returns", text)
        self.assertIn("Reuse:", text)
        self.assertNotIn("disable-model-invocation", text)
        shared = script.analysis()
        roles = ("senior-functional-consultant", "senior-developer")
        self.assertLess(len(shared.role_brief(*roles)), len(shared.role_preamble(*roles)) // 2)
        self.assertEqual(script.MAX_TOKENS, 8000)
        self.assertEqual(script.CODE_CHARS, 8000)
