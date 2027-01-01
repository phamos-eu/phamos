# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The implementation plan label starts a draft that begins with the user story."""

import importlib.util
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from phamos.tests.compat import FrappeTestCase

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


PLAN = (
    "## 1. User story and acceptance criteria\n\n"
    "As a user, I want save to work, so that I can keep my changes.\n\n"
    "Acceptance criteria:\n- Save keeps the form.\n\n"
    "## 2. Summary\n\nWe make Save keep the form.\n\n"
    "## 3. Which files we change\n\n"
    "- `phamos/form.js` — save the form.\n\n"
    "Files to change:\n- phamos/form.js\n\n"
    "## 4. Decisions to make\n\n"
    "No decision is waiting. Reply approved to accept this."
)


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

        def planner(title, description, thread, images, code, has_story=False):
            calls.append(1)
            if len(calls) == 1:
                self.assertFalse(script.plan_issue(gitlab, _issue()))
            return PLAN

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_planner", side_effect=planner),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script._SOURCE_CACHE = {}
            posted = script.plan_issue(gitlab, _issue())

        self.assertTrue(posted)
        self.assertEqual(calls, [1])
        self.assertEqual(len(notes), 1)
        self.assertIn("## 1. User story and acceptance criteria", notes[0]["body"])
        self.assertIn("We make Save keep the form.", updates[0])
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

        def planner(title, description, thread, images, code, has_story=False):
            self.assertFalse(has_story)
            return PLAN.replace("We make Save keep the form.", "Ship the whole feature.")

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_planner", side_effect=planner),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script._SOURCE_CACHE = {}
            posted = script.plan_issue(FakeGitLab(), _issue())

        self.assertTrue(posted)
        self.assertEqual(label_updates, [])
        self.assertIn("kind=summary", posts[-1])
        self.assertIn("reply=0", posts[-1])
        self.assertIn("## 1. User story and acceptance criteria", posts[-1])
        self.assertIn("Ship the whole feature.", posts[-1])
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
        summary = script.comment_body(1, "summary", "0", PLAN)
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

        def planner(title, description, thread, images, code, has_story=False):
            self.assertIn("Sales Invoice.", thread)
            return PLAN.replace("We make Save keep the form.", "Should it run on submit? I recommend yes.")

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_planner", side_effect=planner),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script._SOURCE_CACHE = {}
            posted = script.plan_issue(FakeGitLab(), _issue())
        self.assertTrue(posted)
        self.assertIn("kind=summary", posts[-1])
        self.assertIn("reply=4", posts[-1])
        self.assertIn("Should it run on submit?", posts[-1])

    def test_a_reply_in_the_plan_thread_updates_the_plan(self):
        script = _ci_script()
        summary = script.comment_body(1, "summary", "0", PLAN)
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

        def planner(title, description, thread, images, code, has_story=False):
            self.assertIn("Recommendation: A", thread)
            self.assertIn("drop that decision from Decisions to make", thread)
            return PLAN.replace("We make Save keep the form.", "Fixed buckets, as replied.")

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_planner", side_effect=planner),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script._SOURCE_CACHE = {}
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
        summary = script.comment_body(2, "summary", "0", PLAN)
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

        def planner(title, description, thread, images, code, has_story=False):
            self.assertIn("Keep the first requirement about closed tickets.", thread)
            self.assertIn("The Touch time function was not in the excerpts.", thread)
            self.assertIn("Implement:", thread)
            return PLAN.replace("We make Save keep the form.", "Reuse the Touch time query.")

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_planner", side_effect=planner),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script._SOURCE_CACHE = {}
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
            return PLAN

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_planner", side_effect=planner),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script._SOURCE_CACHE = {}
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
            patch.object(script, "call_planner", return_value=PLAN),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "AI_ISSUE_POLL_LIMIT": "1"}),
        ):
            script._SOURCE_CACHE = {}
            script.poll(FakeGitLab())
        self.assertEqual(seen["labels"], "implementation plan,phriend,ready for bot")
        self.assertEqual(posts[-1], "/issues/9/notes")

    def test_planning_sends_matching_repository_code(self):
        script = _ci_script()
        seen = {}

        def planner(title, description, thread, images, code, has_story=False):
            seen["code"] = code
            return PLAN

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
            script._SOURCE_CACHE = {}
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

    def test_search_finds_a_file_in_another_bench_app(self):
        script = _ci_script()
        with tempfile.TemporaryDirectory() as bench:
            custom = os.path.join(bench, "phamos")
            other = os.path.join(bench, "erpnext", "erpnext")
            os.makedirs(custom)
            os.makedirs(other)
            with open(os.path.join(other, "timesheet.py"), "w", encoding="utf-8") as handle:
                handle.write("def last_changed_by():\n    return 'editor'\n")
            script._SOURCE_CACHE = {}
            with patch.dict(os.environ, {"AI_ISSUE_REPO": custom, "AI_ISSUE_STD_APPS": bench}):
                text, count = script.search_bench(
                    "Timesheet last changed",
                    "Who last changed the timesheet?",
                    "",
                )
        self.assertGreaterEqual(count, 1)
        self.assertIn("erpnext/erpnext/timesheet.py", text)
        self.assertIn("last_changed_by", text)

    def test_approval_must_be_the_whole_reply(self):
        script = _ci_script()
        summary = script.comment_body(1, "summary", "0", PLAN)
        notes = [
            {"id": 3, "body": summary, "system": False},
            {"id": 4, "body": "approved, but change the permission", "system": False},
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
                raise AssertionError("labels changed on a correction")

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_planner", return_value=PLAN),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script._SOURCE_CACHE = {}
            posted = script.plan_issue(FakeGitLab(), _issue())
        self.assertTrue(posted)
        self.assertIn("kind=summary", posts[-1])

    def test_the_plan_prompt_does_not_load_skills(self):
        script = _ci_script()
        text = script.system_prompt()
        self.assertNotIn("# Senior Functional Consultant", text)
        self.assertNotIn("# Senior Developer", text)
        self.assertIn("## 1. User story and acceptance criteria", text)
        self.assertIn("## 2. Summary", text)
        self.assertIn("## 3. Which files we change", text)
        self.assertIn("## 4. Decisions to make", text)
        self.assertIn("The person reading the task is not a developer", text)
        self.assertIn("everyday words", text)
        self.assertIn("Files to change:", text)
        self.assertIn("Do not invent a path", text)
        self.assertIn("standard and custom", text)
        self.assertIn("If a gap remains, add that gap in this custom app only", text)
        self.assertIn("If any app already has a feature that fulfills the request", text)
        self.assertIn("No code change", text)
        self.assertIn("Do not list a file from frappe, erpnext, hrms, or any other app", text)
        self.assertEqual(script.MAX_TOKENS, 8000)
        self.assertEqual(script.CODE_CHARS, 12000)
