# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The plan-drafted label opens one merge request."""

import base64
import email.message
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import types
import urllib.error
import urllib.parse
from pathlib import Path
from unittest.mock import MagicMock, patch

from phamos.tests.compat import FrappeTestCase

from phamos.gitlab_integration import issue_implement


def _ci_script():
    path = Path(__file__).resolve().parents[2] / ".gitlab" / "ai_issue_implement.py"
    spec = importlib.util.spec_from_file_location("ai_issue_implement", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _plan_script():
    path = Path(__file__).resolve().parents[2] / ".gitlab" / "ai_issue_plan.py"
    spec = importlib.util.spec_from_file_location("ai_issue_plan_for_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GITLAB = "https://git.example.test"
PROJECT = "https://git.example.test/phamos/phamos"
PLAN = (
    "## Requirements\n\n- Show the last editor.\n\n"
    "## Implementation plan\n\n- Add a form script and a test."
)
SOURCE = "phamos/public/js/timesheet_record.js"
TEST = "phamos/public/js/test_timesheet_record.js"


def _label(title):
    return {"title": title}


def _issue(**kwargs):
    data = {
        "iid": 7,
        "title": "Save button does nothing",
        "description": "Clicking save does nothing",
        "web_url": f"{PROJECT}/-/issues/7",
        "labels": ["plan-drafted", "phriend", "ready for bot"],
    }
    data.update(kwargs)
    return data


def _missing():
    return urllib.error.HTTPError(
        f"{GITLAB}/missing",
        404,
        "missing",
        email.message.EmailMessage(),
        io.BytesIO(b""),
    )


def _http(code):
    return urllib.error.HTTPError(
        f"{GITLAB}/denied",
        code,
        "denied",
        email.message.EmailMessage(),
        io.BytesIO(b""),
    )


def _stream(response):
    """A streamed message whose final message is `response`."""
    stream = MagicMock()
    stream.__enter__.return_value = stream
    stream.__exit__.return_value = False
    stream.get_final_message.return_value = response
    return stream


def _change():
    return {
        "kind": "change",
        "title": "Show the last editor on the timesheet record",
        "description": "The form script reads modified_by.",
        "files": [
            {"path": SOURCE, "content": "frappe.ui.form.on('Timesheet Record', {});\n"},
            {"path": TEST, "content": "QUnit.test('shows the editor', function() {});\n"},
        ],
    }


class RecordingGitLab:
    def __init__(self, notes, files=None, mrs=None, branches=None, changes=None, compares=None):
        self.notes = list(notes)
        self.files = dict(files or {})
        self.mrs = list(mrs or [])
        self.branches = set(branches or [])
        self.changes = {str(key): value for key, value in (changes or {}).items()}
        self.compares = dict(compares or {})
        self.posts = []
        self.puts = []
        self.server = GITLAB
        self.commit_error = None

    def get(self, path, **params):
        if path.endswith("/notes"):
            return list(self.notes)
        if path.startswith("/issues/") and path.endswith("/related_merge_requests"):
            return list(self.mrs)
        if path == "/merge_requests":
            state = params.get("state")
            source = params.get("source_branch")
            rows = list(self.mrs)
            if state and state != "all":
                rows = [mr for mr in rows if mr.get("state", "opened") == state]
            if source:
                rows = [
                    mr for mr in rows
                    if not mr.get("source_branch") or mr.get("source_branch") == source
                ]
            return rows
        if path.startswith("/merge_requests/") and path.endswith("/changes"):
            iid = urllib.parse.unquote(path.split("/merge_requests/", 1)[1].split("/", 1)[0])
            return {"changes": list(self.changes.get(iid, []))}
        if path.startswith("/merge_requests/"):
            iid = urllib.parse.unquote(path.rsplit("/", 1)[-1])
            for mr in self.mrs:
                if str(mr.get("iid")) == iid:
                    return mr
            raise _missing()
        if path == "/repository/compare":
            key = (params.get("from"), params.get("to"))
            return {"diffs": list(self.compares.get(key, []))}
        if path.startswith("/repository/branches/"):
            name = urllib.parse.unquote(path.split("/repository/branches/", 1)[1])
            if name not in self.branches:
                raise _missing()
            return {"name": name}
        if path.startswith("/repository/files/"):
            key = urllib.parse.unquote(path.split("/repository/files/", 1)[1])
            if key not in self.files:
                raise _missing()
            encoded = base64.b64encode(self.files[key].encode()).decode()
            return {"encoding": "base64", "content": encoded}
        return []

    def download(self, url):
        return None

    def post(self, path, payload):
        if path == "/repository/commits" and self.commit_error:
            raise self.commit_error
        self.posts.append((path, payload))
        if path == "/merge_requests":
            return {"iid": 15, "web_url": f"{PROJECT}/-/merge_requests/15", "title": payload["title"]}
        return {}

    def put(self, path, payload):
        self.puts.append(payload)


class TestIssueImplement(FrappeTestCase):
    def test_only_a_newly_added_plan_drafted_label_is_queued(self):
        payload = {
            "object_attributes": {"action": "update", "iid": 7},
            "project": {"path_with_namespace": "phamos/phamos", "default_branch": "develop"},
            "changes": {
                "labels": {
                    "previous": [_label("implementation plan")],
                    "current": [_label("plan-drafted")],
                }
            },
        }
        with (
            patch("frappe.db.get_single_value", return_value="phamos/phamos"),
            patch("frappe.enqueue") as enqueue,
        ):
            issue_implement.enqueue_issue_implement(payload, ["plan-drafted", "phriend", "ready for bot"], 42)
        enqueue.assert_called_once()
        self.assertEqual(enqueue.call_args.kwargs["issue_iid"], "7")

        with (
            patch("frappe.db.get_single_value", return_value="phamos/phamos"),
            patch("frappe.enqueue") as enqueue,
        ):
            issue_implement.enqueue_issue_implement(
                {
                    "object_attributes": {"action": "update", "iid": 7},
                    "project": {"path_with_namespace": "phamos/phamos", "default_branch": "develop"},
                    "changes": {
                        "labels": {
                            "previous": [_label("plan-drafted")],
                            "current": [_label("mr-opened")],
                        }
                    },
                },
                ["mr-opened", "phriend", "ready for bot"],
                42,
            )
        enqueue.assert_called_once()
        self.assertEqual(enqueue.call_args.kwargs["label"], "mr-opened")

    def test_a_newly_added_revision_needed_label_is_queued(self):
        payload = {
            "object_attributes": {"action": "update", "iid": 2321},
            "project": {"path_with_namespace": "phamos/phamos", "default_branch": "develop"},
            "changes": {
                "labels": {
                    "previous": [_label("mr-opened")],
                    "current": [_label("mr-opened"), _label("Revision Needed")],
                }
            },
        }
        with (
            patch("frappe.db.get_single_value", return_value="phamos/phamos"),
            patch("frappe.enqueue") as enqueue,
        ):
            issue_implement.enqueue_issue_implement(
                payload, ["mr-opened", "Revision Needed", "phriend", "ready for bot"], 42,
            )
        enqueue.assert_called_once()
        self.assertEqual(enqueue.call_args.kwargs["issue_iid"], "2321")
        self.assertEqual(enqueue.call_args.kwargs["label"], "Revision Needed")

    def test_a_draft_without_phriend_does_not_start_a_pipeline(self):
        payload = {
            "object_attributes": {"action": "open", "iid": 7},
            "project": {"path_with_namespace": "phamos/phamos", "default_branch": "develop"},
        }
        with (
            patch("frappe.db.get_single_value", return_value="phamos/phamos"),
            patch("frappe.enqueue") as enqueue,
        ):
            issue_implement.enqueue_issue_implement(payload, ["plan-drafted"], 42)
        enqueue.assert_not_called()

        with (
            patch("frappe.db.get_single_value", return_value="phamos/phamos"),
            patch("frappe.enqueue") as enqueue,
        ):
            issue_implement.enqueue_issue_implement(payload, ["plan-drafted", "phriend"], 42)
        enqueue.assert_not_called()

    def test_an_approved_summary_is_the_draft_plan(self):
        script = _ci_script()
        summary = _plan_script().comment_body(2, "summary", "4", PLAN)
        self.assertEqual(
            script.draft_text([
                {"id": 5, "body": summary},
                {"id": 6, "body": "approved"},
            ]),
            PLAN,
        )

    def test_a_different_project_does_not_start_a_pipeline(self):
        payload = {
            "object_attributes": {"action": "open", "iid": 7},
            "project": {"path_with_namespace": "customer/app", "default_branch": "main"},
        }
        with (
            patch("frappe.db.get_single_value", return_value="phamos/phamos"),
            patch("frappe.enqueue") as enqueue,
        ):
            issue_implement.enqueue_issue_implement(payload, ["plan-drafted", "phriend", "ready for bot"], 99)
        enqueue.assert_not_called()

    def test_the_pipeline_is_started_with_the_plan_drafted_label(self):
        settings = MagicMock(gitlab_url=GITLAB + "/")
        response = MagicMock(status_code=201, text="")
        with (
            patch.object(issue_implement, "_access_token", return_value="glpat-test"),
            patch("frappe.get_single", return_value=settings),
            patch.object(issue_implement.requests, "post", return_value=response) as post,
        ):
            issue_implement.trigger_implement_pipeline("42", "7", "develop")
        post.assert_called_once_with(
            f"{GITLAB}/api/v4/projects/42/pipeline",
            headers={"PRIVATE-TOKEN": "glpat-test"},
            json={
                "ref": "develop",
                "variables": [
                    {"key": "AI_ISSUE_IID", "value": "7"},
                    {"key": "AI_ISSUE_LABEL", "value": "plan-drafted"},
                ],
            },
            timeout=30,
        )

    def test_a_change_opens_one_merge_request(self):
        script = _ci_script()
        plan = _plan_script().comment_body(3, "plan", "6", PLAN)
        gl = RecordingGitLab([{"id": 8, "body": plan, "system": False}])
        seen = {}

        def implement(*args):
            seen["plan"] = args[2]
            return _change()

        published = {}

        def publish(gitlab, **kwargs):
            published.update(kwargs)
            return {
                "iid": 15,
                "web_url": f"{PROJECT}/-/merge_requests/15",
                "title": kwargs["title"],
            }

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", side_effect=implement),
            patch.object(script, "run_git_publish", side_effect=publish),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "CI_COMMIT_REF_NAME": "develop"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, _issue())

        self.assertTrue(posted)
        self.assertIn("Implementation plan", seen["plan"])
        self.assertEqual(published["branch"], "phamos/phamos#7_develop")
        self.assertEqual(published["start"], "develop")
        self.assertEqual(published["base"], "develop")
        self.assertEqual(
            [item["file_path"] for item in published["files"]],
            [SOURCE, TEST],
        )
        self.assertTrue(all(item["action"] == "create" for item in published["files"]))
        description = published["description"]
        self.assertIn("## Description", description)
        self.assertIn("The form script reads modified_by.", description)
        self.assertIn("**Key changes:**", description)
        self.assertIn("**Related issue(s)/ticket(s):**", description)
        self.assertIn(f"Relates to GitLab Issue #7: {PROJECT}/-/issues/7", description)
        self.assertIn("**Testing done:**", description)
        self.assertIn("**Screenshots & GIFs (if applicable):**", description)
        self.assertIn("Not applicable.", description)
        self.assertIn("**Further comments/notes (optional):**", description)
        self.assertIn("does not merge", description)
        self.assertIn("**Checklist:**", description)
        self.assertIn("* [ ] I have performed a self-review of my code.", description)
        self.assertIn("* [ ] I have added or updated unit tests.", description)
        self.assertIn("* [ ] I have updated the documentation (if necessary).", description)
        self.assertIn("* [ ] I have followed the project's coding style guidelines.", description)
        self.assertLess(description.index("## Description"), description.index("**Key changes:**"))
        self.assertLess(description.index("**Key changes:**"), description.index("**Related issue(s)/ticket(s):**"))
        self.assertLess(
            description.index("**Related issue(s)/ticket(s):**"),
            description.index("**Testing done:**"),
        )
        self.assertLess(description.index("**Testing done:**"), description.index("**Screenshots & GIFs"))
        self.assertLess(description.index("**Screenshots & GIFs"), description.index("**Further comments"))
        self.assertLess(description.index("**Further comments"), description.index("**Checklist:**"))
        self.assertFalse(any(path == "/repository/commits" for path, _payload in gl.posts))
        self.assertFalse(any(path == "/merge_requests" for path, _payload in gl.posts))
        note = next(payload["body"] for path, payload in gl.posts if path == "/issues/7/notes")
        self.assertIn("kind=mr", note)
        self.assertIn("mr=15", note)
        self.assertIn(f"{PROJECT}/-/merge_requests/15", note)
        self.assertEqual(gl.puts, [{
            "add_labels": "mr ready for merge",
            "remove_labels": "plan-drafted,mr-opened",
        }])

    def test_no_change_posts_the_finding_and_skips_the_merge_request(self):
        script = _ci_script()
        plan = _plan_script().comment_body(3, "plan", "6", PLAN)
        gl = RecordingGitLab([{"id": 8, "body": plan, "system": False}])

        def implement(*args):
            return {
                "kind": "no-change",
                "body": "The form sidebar already shows Modified and Modified By.",
            }

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", side_effect=implement),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, _issue())

        self.assertTrue(posted)
        self.assertFalse(any(path == "/repository/commits" for path, _payload in gl.posts))
        self.assertFalse(any(path == "/merge_requests" for path, _payload in gl.posts))
        note = next(payload["body"] for path, payload in gl.posts if path.endswith("/notes"))
        self.assertIn("kind=no-change", note)
        self.assertIn("Modified By", note)
        self.assertEqual(gl.puts, [{
            "add_labels": "no-change",
            "remove_labels": "plan-drafted",
        }])

    def test_an_existing_app_feature_needs_no_custom_app_change(self):
        script = _ci_script()
        plan = _plan_script().comment_body(
            3,
            "plan",
            "6",
            "## 3. Which files we change\n\n"
            "No code change. ERPNext already lets a user save the form.\n\n"
            "Files to change:\n- none\n",
        )
        gl = RecordingGitLab([{"id": 8, "body": plan, "system": False}])

        def implement(*args):
            return {"kind": "no-change", "body": "ERPNext already lets a user save the form."}

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", side_effect=implement),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, _issue())

        self.assertTrue(posted)
        self.assertFalse(script.plan_requires_code(script.draft_text([{"id": 8, "body": plan}])))
        note = next(payload["body"] for path, payload in gl.posts if path.endswith("/notes"))
        self.assertIn("kind=no-change", note)
        self.assertEqual(gl.puts[0]["add_labels"], "no-change")

    def test_a_failed_plan_point_is_named_in_the_merge_request(self):
        script = _ci_script()
        body = (
            "## 3. Which files we change\n"
            "- Create phamos/time_per_ticket_chart.py.\n"
            "- Add the whitelisted get_time_per_ticket(projects, issue_scope, from_date, to_date).\n"
            "- In phamos/gitlab_issue_dashboard.js, draw the chart.\n\n"
            "Files to change:\n"
            f"- {SOURCE}\n- {TEST}\n"
        )
        plan = _plan_script().comment_body(3, "plan", "6", body)
        gl = RecordingGitLab([{"id": 8, "body": plan, "system": False}])
        published = {}

        def implement(*args, **kwargs):
            point = args[6] if len(args) > 6 else kwargs.get("point")
            if "gitlab_issue_dashboard.js" in str(point or ""):
                return {
                    "kind": "failed",
                    "body": "The reply was not a merge request with a test.",
                }
            return _change()

        def publish(_gl, **kwargs):
            published.update(kwargs)
            return {
                "iid": 15,
                "web_url": f"{PROJECT}/-/merge_requests/15",
                "title": kwargs["title"],
            }

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", side_effect=implement),
            patch.object(script, "run_git_publish", side_effect=publish),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "CI_COMMIT_REF_NAME": "develop"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, _issue())

        self.assertTrue(posted)
        self.assertIn("Not built:", published["description"])
        self.assertIn("gitlab_issue_dashboard.js", published["description"])
        self.assertEqual(gl.puts[0]["add_labels"], "mr-opened")

    def test_the_opened_notice_is_one_reply_on_the_persons_message(self):
        script = _ci_script()

        class GitLab(RecordingGitLab):
            def get(self, path, **params):
                if path.endswith("/discussions"):
                    return [{
                        "id": "thread-user",
                        "notes": [{
                            "id": 4,
                            "body": "approved",
                            "system": False,
                            "author": {"username": "sonali"},
                        }],
                    }]
                return super().get(path, **params)

            def post(self, path, payload):
                super().post(path, payload)
                self.notes.append({
                    "id": 20 + len(self.notes),
                    "body": payload["body"],
                    "system": False,
                })

        gl = GitLab([])
        issue = _issue()
        script.finish(gl, issue, "mr", "Opened !1490: Add the chart", "1490")
        script.finish(gl, issue, "mr", "Opened !1490: Add the chart again", "1490")
        replies = [path for path, _payload in gl.posts if "/discussions/" in path]
        self.assertEqual(replies, ["/issues/7/discussions/thread-user/notes"])

    def test_an_open_merge_request_receives_the_remaining_file(self):
        script = _ci_script()
        body = (
            "## 3. Which files we change\n"
            "- Create phamos/time_per_ticket_chart.py.\n"
            "- In phamos/gitlab_issue_dashboard.js, draw the chart.\n\n"
            "Files to change:\n"
            "- phamos/time_per_ticket_chart.py\n"
            "- phamos/gitlab_issue_dashboard.js\n"
        )
        plan = _plan_script().comment_body(3, "plan", "6", body)
        published = {}
        seen = []

        def implement(*args, **kwargs):
            point = args[6] if len(args) > 6 else kwargs.get("point")
            seen.append(point)
            return {
                "kind": "change",
                "title": "Show the chart",
                "description": "The page draws the buckets.",
                "files": [
                    {"path": "phamos/gitlab_issue_dashboard.js", "content": "chart();\n"},
                    {"path": TEST, "content": "QUnit.test('chart', function() {});\n"},
                ],
            }

        def publish(_gl, **kwargs):
            published.update(kwargs)
            return {
                "iid": 15,
                "web_url": f"{PROJECT}/-/merge_requests/15",
                "title": kwargs["title"],
            }

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", side_effect=implement),
            patch.object(script, "run_git_publish", side_effect=publish),
            patch.object(script, "changed_paths", return_value=["phamos/time_per_ticket_chart.py"]),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "CI_COMMIT_REF_NAME": "develop"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            issue = _issue()
            gl = RecordingGitLab(
                [{"id": 8, "body": plan, "system": False}],
                mrs=[{
                    "iid": 15,
                    "state": "opened",
                    "source_branch": script.branch_name(issue),
                    "title": "Add the chart",
                    "web_url": f"{PROJECT}/-/merge_requests/15",
                }],
            )
            posted = script.implement_issue(gl, issue)

        self.assertTrue(posted)
        self.assertEqual(len(seen), 1)
        self.assertIn("gitlab_issue_dashboard.js", seen[0])
        self.assertNotIn("time_per_ticket_chart.py", seen[0])
        note = next(payload["body"] for path, payload in gl.posts if path.endswith("/notes"))
        self.assertIn("Updated !15", note)
        self.assertEqual(gl.puts[0]["add_labels"], "mr ready for merge")
        self.assertIn("mr-opened", gl.puts[0]["remove_labels"])
        self.assertIn("gitlab_issue_dashboard.js", published["files"][0]["file_path"])

    def test_mr_opened_checks_the_merge_request_and_marks_it_ready(self):
        script = _ci_script()
        body = (
            "## 3. Which files we change\n"
            "- Create phamos/time_per_ticket_chart.py.\n"
            "- In phamos/gitlab_issue_dashboard.js, draw the chart.\n\n"
            "Files to change:\n"
            "- phamos/time_per_ticket_chart.py\n"
            "- phamos/gitlab_issue_dashboard.js\n"
        )
        plan = _plan_script().comment_body(3, "plan", "6", body)

        def implement(*args, **kwargs):
            return {
                "kind": "change",
                "title": "Show the chart",
                "description": "The page draws the buckets.",
                "files": [
                    {"path": "phamos/gitlab_issue_dashboard.js", "content": "chart();\n"},
                    {"path": TEST, "content": "QUnit.test('chart', function() {});\n"},
                ],
            }

        def publish(_gl, **kwargs):
            return {
                "iid": 15,
                "web_url": f"{PROJECT}/-/merge_requests/15",
                "title": kwargs["title"],
            }

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", side_effect=implement),
            patch.object(script, "run_git_publish", side_effect=publish),
            patch.object(script, "changed_paths", return_value=["phamos/time_per_ticket_chart.py"]),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "CI_COMMIT_REF_NAME": "develop"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            issue = _issue(labels=["mr-opened", "phriend", "ready for bot"])
            gl = RecordingGitLab(
                [{"id": 8, "body": plan, "system": False}],
                mrs=[{
                    "iid": 15,
                    "state": "opened",
                    "source_branch": script.branch_name(issue),
                    "title": "Add the chart",
                    "web_url": f"{PROJECT}/-/merge_requests/15",
                }],
            )
            posted = script.implement_issue(gl, issue)

        self.assertTrue(posted)
        self.assertEqual(gl.puts[0]["add_labels"], "mr ready for merge")
        self.assertIn("mr-opened", gl.puts[0]["remove_labels"])

    def test_a_chart_point_includes_the_touch_time_refresh_line(self):
        script = _ci_script()
        root = Path(__file__).resolve().parents[2]
        point = (
            "In phamos/gitlab_integration/page/gitlab_issue_dashboard/gitlab_issue_dashboard.js, "
            "add the chart block after the Touch Time card. Insert a container div after "
            "this.$touchTimeKpis in makeLayout. Call it from the same place the card is refreshed. "
            "Dates come from getFilterContext() in "
            "phamos/gitlab_integration/page/gitlab_issue_dashboard/gitlab_issue_dashboard_drilldown.js."
        )
        script.analysis()._SOURCE_CACHE = None
        text, count = script.point_excerpts(point, str(root))
        self.assertGreaterEqual(count, 2)
        self.assertIn("this.$touchTimeKpis = root.find", text)
        self.assertIn("this.renderTouchTimeKpis();", text)
        self.assertIn("exact_from_date", text)

    def test_a_follow_up_edit_uses_the_test_already_on_the_merge_request(self):
        script = _ci_script()
        body = (
            "## 3. Which files we change\n"
            "- Create phamos/time_per_ticket_chart.py.\n"
            "- In phamos/gitlab_issue_dashboard.js, draw the chart.\n\n"
            "Files to change:\n"
            "- phamos/time_per_ticket_chart.py\n"
            "- phamos/gitlab_issue_dashboard.js\n"
        )
        plan = _plan_script().comment_body(3, "plan", "6", body)
        published = {}

        def implement(*args, **kwargs):
            return {
                "kind": "change",
                "title": "Show the chart",
                "description": "The page draws the buckets.",
                "files": [{"path": "phamos/gitlab_issue_dashboard.js", "content": "chart();\n"}],
            }

        def publish(_gl, **kwargs):
            published.update(kwargs)
            return {"iid": 15, "web_url": f"{PROJECT}/-/merge_requests/15", "title": kwargs["title"]}

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", side_effect=implement),
            patch.object(script, "run_git_publish", side_effect=publish),
            patch.object(script, "changed_paths", return_value=[
                "phamos/time_per_ticket_chart.py",
                "phamos/test_time_per_ticket_chart.py",
            ]),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "CI_COMMIT_REF_NAME": "develop"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            issue = _issue(labels=["mr-opened", "phriend", "ready for bot"])
            gl = RecordingGitLab(
                [{"id": 8, "body": plan, "system": False}],
                mrs=[{
                    "iid": 15,
                    "state": "opened",
                    "source_branch": script.branch_name(issue),
                    "title": "Add the chart",
                }],
            )
            posted = script.implement_issue(gl, issue)

        self.assertTrue(posted)
        self.assertEqual(published["files"][0]["file_path"], "phamos/gitlab_issue_dashboard.js")
        self.assertEqual(gl.puts[0]["add_labels"], "mr ready for merge")

    def test_an_unfinished_plan_point_is_not_opened(self):
        script = _ci_script()
        body = (
            "## 3. Which files we change\n"
            "- Add the editor line in the form script.\n"
            "- Prove the empty case in the test.\n\n"
            "Files to change:\n"
            f"- {SOURCE}\n- {TEST}\n"
        )
        plan = _plan_script().comment_body(3, "plan", "6", body)
        gl = RecordingGitLab([{"id": 8, "body": plan, "system": False}])

        def implement(*args, **kwargs):
            point = args[6] if len(args) > 6 else kwargs.get("point")
            if point == TEST:
                return {
                    "kind": "no-change",
                    "body": "I could not see the test file, so I made no edit.",
                }
            return _change()

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", side_effect=implement),
            patch.object(script, "run_git_publish", side_effect=AssertionError("should not push")),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, _issue())

        self.assertTrue(posted)
        note = next(payload["body"] for path, payload in gl.posts if path.endswith("/notes"))
        self.assertIn("kind=failed", note)
        self.assertIn(TEST, note)
        self.assertEqual(gl.puts[0]["add_labels"], "implement-failed")

    def test_an_existing_result_does_not_open_another_merge_request(self):
        script = _ci_script()
        note = script.comment_body("mr", "Opened !15: Show the editor", "15")
        gl = RecordingGitLab(
            [{"id": 9, "body": note, "system": False}],
            mrs=[{"iid": 15, "state": "opened"}],
        )

        with patch.object(script, "call_implement", side_effect=AssertionError("model ran again")):
            posted = script.implement_issue(gl, _issue())

        self.assertFalse(posted)
        self.assertEqual(gl.posts, [])
        self.assertEqual(gl.puts, [{
            "add_labels": "mr-opened",
            "remove_labels": "plan-drafted",
        }])

    def test_a_closed_merge_request_is_implemented_again(self):
        script = _ci_script()
        plan = _plan_script().comment_body(3, "plan", "6", PLAN)
        note = script.comment_body("mr", "Opened !15: Show the editor", "15")
        gl = RecordingGitLab(
            [
                {"id": 8, "body": plan, "system": False},
                {"id": 9, "body": note, "system": False},
            ],
            mrs=[{"iid": 15, "state": "closed"}],
        )
        published = {}

        def publish(_gl, **kwargs):
            published.update(kwargs)
            return {
                "iid": 16,
                "web_url": f"{PROJECT}/-/merge_requests/16",
                "title": kwargs["title"],
            }

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", return_value=_change()),
            patch.object(script, "run_git_publish", side_effect=publish),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "CI_COMMIT_REF_NAME": "develop"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, _issue())

        self.assertTrue(posted)
        self.assertEqual(published["branch"], "phamos/phamos#7_develop")
        opened = [payload["body"] for path, payload in gl.posts if path.endswith("/notes")]
        self.assertTrue(any("mr=16" in body for body in opened))
        self.assertEqual(gl.puts[0]["add_labels"], "mr ready for merge")

    def test_an_open_merge_request_is_reused(self):
        script = _ci_script()
        plan = _plan_script().comment_body(3, "plan", "6", PLAN)
        gl = RecordingGitLab(
            [{"id": 8, "body": plan, "system": False}],
            mrs=[{
                "iid": 15,
                "title": "Show the editor",
                "web_url": f"{PROJECT}/-/merge_requests/15",
            }],
        )

        with patch.object(script, "call_implement", side_effect=AssertionError("model ran again")):
            posted = script.implement_issue(gl, _issue())

        self.assertTrue(posted)
        self.assertFalse(any(path == "/repository/commits" for path, _payload in gl.posts))
        note = next(payload["body"] for path, payload in gl.posts if path.endswith("/notes"))
        self.assertIn("!15", note)
        self.assertEqual(gl.puts[0]["add_labels"], "mr-opened")

    def test_a_bad_reply_is_marked_failed(self):
        script = _ci_script()
        plan = _plan_script().comment_body(3, "plan", "6", PLAN)
        gl = RecordingGitLab([{"id": 8, "body": plan, "system": False}])

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", return_value={
                "kind": "failed",
                "body": "The reply was not a merge request with a test.",
            }),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, _issue())

        self.assertTrue(posted)
        note = next(payload["body"] for path, payload in gl.posts if path.endswith("/notes"))
        self.assertIn("kind=failed", note)
        self.assertEqual(gl.puts[0]["add_labels"], "implement-failed")
        self.assertFalse(any(path == "/merge_requests" for path, _payload in gl.posts))

    def test_a_refused_push_does_not_open_a_merge_request(self):
        script = _ci_script()
        plan = _plan_script().comment_body(3, "plan", "6", PLAN)
        gl = RecordingGitLab([{"id": 8, "body": plan, "system": False}])

        def publish(*_args, **_kwargs):
            raise script.GitPublishError(
                403,
                "GitLab returned 403. GITLAB_AI_DEVELOPER needs permission "
                "to push a branch and to open a merge request.",
            )

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", return_value=_change()),
            patch.object(script, "run_git_publish", side_effect=publish),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "CI_COMMIT_REF_NAME": "develop"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, _issue())

        self.assertTrue(posted)
        note = next(payload["body"] for path, payload in gl.posts if path.endswith("/notes"))
        self.assertIn("kind=failed", note)
        self.assertIn("403", note)
        self.assertIn("GITLAB_AI_DEVELOPER", note)
        self.assertFalse(any(path == "/merge_requests" for path, _payload in gl.posts))
        self.assertEqual(gl.puts[0]["add_labels"], "implement-failed")

    def test_files_that_already_match_do_not_open_a_merge_request(self):
        script = _ci_script()
        plan = _plan_script().comment_body(3, "plan", "6", PLAN)
        change = _change()
        gl = RecordingGitLab(
            [{"id": 8, "body": plan, "system": False}],
            files={item["path"]: item["content"] for item in change["files"]},
        )

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", return_value=change),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, _issue())

        self.assertTrue(posted)
        self.assertFalse(any(path == "/repository/commits" for path, _payload in gl.posts))
        note = next(payload["body"] for path, payload in gl.posts if path.endswith("/notes"))
        self.assertIn("kind=no-change", note)
        self.assertEqual(gl.puts[0]["add_labels"], "no-change")

    def test_poll_skips_an_issue_that_already_has_a_result(self):
        script = _ci_script()
        done = _issue(iid=8)
        fresh = _issue(iid=9)
        marker = script.comment_body("mr", "Opened !4: Done", "4")
        plan = _plan_script().comment_body(3, "plan", "6", PLAN)
        posts = []

        class FakeGitLab(RecordingGitLab):
            def get(self, path, **params):
                if path == "/issues":
                    return [done, fresh]
                if path == "/issues/8/notes":
                    return [{"id": 1, "body": marker, "system": False}]
                if path == "/issues/9/notes":
                    return [{"id": 2, "body": plan, "system": False}]
                return super().get(path, **params)

            def post(self, path, payload):
                posts.append(path)
                return super().post(path, payload)

        gl = FakeGitLab([], mrs=[{
            "iid": 4,
            "state": "opened",
            "source_branch": "phamos/phamos#8_develop",
        }])
        published = []

        def publish(_gl, **kwargs):
            published.append(kwargs["branch"])
            return {
                "iid": 15,
                "web_url": f"{PROJECT}/-/merge_requests/15",
                "title": kwargs["title"],
            }

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", return_value=_change()),
            patch.object(script, "run_git_publish", side_effect=publish),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "AI_ISSUE_POLL_LIMIT": "1", "CI_COMMIT_REF_NAME": "develop"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            script.poll(gl)
        self.assertEqual(posts, ["/issues/9/notes"])
        self.assertEqual(published, ["phamos/phamos#9_develop"])

    def test_the_branch_is_the_issue_reference_plus_the_target(self):
        script = _ci_script()
        issue = _issue(iid=1952, references={"full": "phamos/phamos#1952"})
        with patch.dict(os.environ, {"CI_COMMIT_REF_NAME": "develop"}):
            self.assertEqual(script.branch_name(issue), "phamos/phamos#1952_develop")

    def test_parse_accepts_a_change_and_rejects_an_unsafe_path(self):
        script = _ci_script()
        parsed = script.parse_implementation(
            '```json\n{"kind":"change","title":"Show the editor","description":"Why",'
            '"files":[{"path":"phamos/test_editor.py","content":"def test_editor():\\n    pass\\n"}]}\n```'
        )
        self.assertEqual(parsed["kind"], "change")
        self.assertEqual(parsed["files"][0]["path"], "phamos/test_editor.py")
        self.assertIsNone(script.parse_implementation(
            '{"kind":"change","title":"Bad","files":[{"path":"../secrets.txt","content":"x"}]}'
        ))
        self.assertIsNone(script.parse_implementation(
            '{"kind":"change","title":"Bad","files":[{"path":".gitlab/ai_issue_implement.py","content":"x"}]}'
        ))
        self.assertIsNone(script.parse_implementation(
            '{"kind":"change","title":"No test","files":[{"path":"phamos/form.js","content":"var x = 1;\\n"}]}'
        ))
        finding = script.parse_implementation('{"kind":"no-change","body":"The sidebar shows it."}')
        self.assertEqual(finding["body"], "The sidebar shows it.")
        filled = script.parse_implementation(
            '{"kind":"change","title":"Show the editor","description":"Why",'
            '"key_changes":["* Read modified_by in the form script."],'
            '"testing":["The test fails when the editor is hidden."],'
            '"screenshots":"Not applicable.","notes":"Followed the plan.",'
            '"files":[{"path":"phamos/test_editor.py","content":"def test_editor():\\n    pass\\n"}]}'
        )
        self.assertEqual(filled["key_changes"], ["Read modified_by in the form script."])
        self.assertEqual(filled["testing"], ["The test fails when the editor is hidden."])
        body = script.merge_description(_issue(), filled)
        self.assertIn("* Read modified_by in the form script.", body)
        self.assertIn("* The test fails when the editor is hidden.", body)
        self.assertIn("* Followed the plan.", body)
        self.assertIn("does not merge", body)
        edited = script.parse_implementation(
            '{"kind":"change","title":"Show the editor","description":"Why",'
            '"files":[{"path":"phamos/form.js","edits":[{"old":"return 1;","new":"return 2;"}]},'
            '{"path":"phamos/test_form.js","content":"def test_form():\\n    pass\\n"}]}'
        )
        self.assertEqual(edited["files"][0]["edits"][0]["new"], "return 2;")
        self.assertIsNone(script.parse_implementation(
            '{"kind":"change","title":"Show the editor","description":"Why",'
            '"files":[{"path":"phamos/form.js","edits":[{"old":"return 1;","new":"return 2;"}]}]}'
        ))
        self.assertEqual(
            script.apply_edits("function ready() {\n    return 1;\n}\n", [{"old": "return 1;\n", "new": "return 2;\n"}]),
            "function ready() {\n    return 2;\n}\n",
        )
        self.assertIsNone(script.apply_edits("return 1;\nreturn 1;\n", [{"old": "return 1;\n", "new": "return 2;\n"}]))
        self.assertEqual(
            script.omitted_plan_files(
                "Files to change:\n- page/dashboard.js\n- phamos/test_page.js\n",
                [{"path": "phamos/gitlab_integration/page/dashboard.js"}],
            ),
            ["phamos/test_page.js"],
        )
        self.assertIsNone(script.safe_path("/etc/passwd"))
        self.assertIsNone(script.safe_path("frappe/hooks.py"))

    def test_the_developer_token_pushes_the_branch_and_opens_the_merge_request(self):
        script = _ci_script()
        calls = []

        def fake_run(args, **kwargs):
            calls.append((args, kwargs.get("env") or {}))
            if "clone" in args:
                os.makedirs(args[-1], exist_ok=True)
            stderr = ""
            if "push" in args:
                stderr = f"remote:   {PROJECT}/-/merge_requests/15\n"
            return subprocess.CompletedProcess(args, 0, "", stderr)

        with (
            patch.object(script.subprocess, "run", side_effect=fake_run),
            patch.dict(os.environ, {
                "CI_SERVER_URL": GITLAB,
                "CI_PROJECT_PATH": "phamos/phamos",
                "GITLAB_AI_DEVELOPER": "glpat-dev",
            }),
        ):
            mr = script.run_git_publish(
                None,
                branch="phamos/phamos#7_develop",
                start="develop",
                base="develop",
                title="Show the editor",
                description="Issue #7\n\nWhy the form changes.",
                commit_message="Show the editor\n\nIssue #7\n",
                files=[{
                    "action": "create",
                    "file_path": SOURCE,
                    "content": "frappe.ui.form.on('Timesheet Record', {});\n",
                }],
            )

        self.assertEqual(mr["iid"], 15)
        self.assertEqual(mr["web_url"], f"{PROJECT}/-/merge_requests/15")
        clone = next(args for args, _env in calls if "clone" in args)
        self.assertIn("credential.helper=", clone)
        self.assertIn("https://oauth2@git.example.test/phamos/phamos.git", clone)
        self.assertNotIn("glpat-dev", " ".join(clone))
        checkout = next(args for args, _env in calls if "checkout" in args)
        self.assertIn("phamos/phamos#7_develop", checkout)
        push = next(args for args, _env in calls if "push" in args)
        self.assertIn("merge_request.create", push)
        self.assertIn("merge_request.target=develop", push)
        self.assertIn("HEAD:refs/heads/phamos/phamos#7_develop", push)
        description = next(arg for arg in push if arg.startswith("merge_request.description="))
        self.assertNotIn("\n", description)
        self.assertIn("Issue #7\\n\\nWhy the form changes.", description)
        env = next(env for args, env in calls if "push" in args)
        self.assertEqual(env["GITLAB_AI_DEVELOPER"], "glpat-dev")
        self.assertTrue(env.get("GIT_ASKPASS"))
        added = next(args for args, _env in calls if "add" in args)
        self.assertIn(SOURCE, added)

    def test_an_edit_updates_the_existing_file(self):
        script = _ci_script()
        gl = RecordingGitLab([], files={"phamos/form.js": "function ready() {\n    return 1;\n}\n"})
        actions = script.commit_actions(gl, "develop", [{
            "path": "phamos/form.js",
            "edits": [{"old": "return 1;\n", "new": "return 2;\n"}],
        }])
        self.assertEqual(actions, [{
            "action": "update",
            "file_path": "phamos/form.js",
            "content": "function ready() {\n    return 2;\n}\n",
        }])

    def test_a_change_that_skips_a_plan_file_is_not_opened(self):
        script = _ci_script()
        body = PLAN + "\n\nFiles to change:\n- phamos/page/dashboard.js\n"
        plan = _plan_script().comment_body(3, "plan", "6", body)
        gl = RecordingGitLab([{"id": 8, "body": plan, "system": False}])

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", return_value=_change()),
            patch.object(script, "run_git_publish", side_effect=AssertionError("should not push")),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "CI_COMMIT_REF_NAME": "develop"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, _issue())

        self.assertTrue(posted)
        note = next(payload["body"] for path, payload in gl.posts if path.endswith("/notes"))
        self.assertIn("kind=failed", note)
        self.assertIn("phamos/page/dashboard.js", note)
        self.assertEqual(gl.puts[0]["add_labels"], "implement-failed")

    def test_a_screen_change_without_a_page_file_is_not_opened(self):
        script = _ci_script()
        drawn = (
            "## 2. What we will do\n\nEach idea you created gets a Delete action.\n\n"
            "### What it will look like\n\n"
            "```\n| Idea title | Actions |\n| Test idea  | [Delete] |\n```\n\n"
            "## 3. Which files we change\n\n"
            "Create phamos/api/idea_delete.py.\n\n"
            "Files to change:\n"
            "- phamos/api/idea_delete.py\n"
            "- phamos/api/test_idea_delete.py\n"
        )
        self.assertTrue(script.screen_without_file(drawn))
        named = drawn.replace(
            "- phamos/api/idea_delete.py\n",
            "- personal_frontend/src/views/Ideas.vue\n- phamos/api/idea_delete.py\n",
        )
        self.assertFalse(script.screen_without_file(named))
        server_only = drawn.replace(
            "```\n| Idea title | Actions |\n| Test idea  | [Delete] |\n```",
            "No screen change. The person checks the idea is gone.",
        )
        self.assertFalse(script.screen_without_file(server_only))
        self.assertFalse(script.screen_without_file(PLAN))

        plan = _plan_script().comment_body(3, "plan", "6", drawn)
        gl = RecordingGitLab([{"id": 8, "body": plan, "system": False}])
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", side_effect=AssertionError("should not implement")),
            patch.object(script, "run_git_publish", side_effect=AssertionError("should not push")),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "CI_COMMIT_REF_NAME": "develop"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, _issue())

        self.assertTrue(posted)
        note = next(payload["body"] for path, payload in gl.posts if path.endswith("/notes"))
        self.assertIn("kind=failed", note)
        self.assertIn("names no screen file", note)
        self.assertEqual(gl.puts[0]["add_labels"], "implement-failed")

    def test_the_search_starts_from_the_files_named_in_the_plan(self):
        script = _ci_script()
        seen = {}

        def implement(*args):
            seen["code"] = args[5]
            return {"kind": "no-change", "body": "The chart is already there."}

        body = (
            "Draw it in `renderTouchTimeKpis` in phamos/gitlab_issue_dashboard.js.\n\n"
            "Files to change:\n- phamos/gitlab_issue_dashboard.js\n"
        )
        plan = _plan_script().comment_body(3, "plan", "6", body)
        gl = RecordingGitLab([{"id": 8, "body": plan, "system": False}])

        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "phamos"))
            with open(os.path.join(root, "phamos", "gitlab_issue_dashboard.js"), "w", encoding="utf-8") as handle:
                handle.write("function renderTouchTimeKpis() {\n    return 1;\n}\n")
            with open(os.path.join(root, "phamos", "save_button.py"), "w", encoding="utf-8") as handle:
                handle.write("save button\n" * 20)
            script.analysis()._SOURCE_CACHE = None
            with (
                patch.object(script, "call_implement", side_effect=implement),
                patch.dict(os.environ, {"AI_ISSUE_REPO": root}),
            ):
                script.implement_issue(gl, _issue())

        self.assertIn("renderTouchTimeKpis", seen["code"])
        self.assertIn("phamos/gitlab_issue_dashboard.js", seen["code"])

    def test_the_implement_prompt_does_not_load_skills(self):
        script = _ci_script()
        text = script.system_prompt()
        self.assertNotIn("# Senior Developer", text)
        self.assertNotIn("# Senior Software Developer", text)
        self.assertNotIn("# Senior Automation Tester", text)
        self.assertNotIn("# Senior Software Tester", text)
        self.assertIn("Return one JSON object", text)
        self.assertIn("## Description", text)
        self.assertIn("**Key changes:**", text)
        self.assertIn("**Related issue(s)/ticket(s):**", text)
        self.assertIn("**Testing done:**", text)
        self.assertIn("**Screenshots & GIFs (if applicable):**", text)
        self.assertIn("**Further comments/notes (optional):**", text)
        self.assertIn("**Checklist:**", text)
        self.assertIn("everyday words", text)
        self.assertIn('"edits"', text)
        self.assertIn("Files to change", text)
        self.assertIn("Do not stop after the new Python file", text)
        self.assertIn("You implement the approved plan and write the tests that prove it.", text)
        self.assertIn("Do not hand this work to another role.", text)
        self.assertIn("A change includes a test that fails without it.", text)
        self.assertNotIn("disable-model-invocation", text)
        self.assertEqual(script.MAX_TOKENS, 6000)
        self.assertIn("smallest edit", text)
        self.assertIn("Do not rewrite a file", text)
        self.assertIn("still write the change", text)
        self.assertIn("Put that missing excerpt in notes", text)

    def test_a_token_limit_keeps_a_finished_reply_and_rejects_a_cut_off_one(self):
        script = _ci_script()
        finished = '{"kind":"no-change","body":"The sidebar shows it."}'
        cut_off = (
            '{"kind":"change","title":"Show the editor","files":'
            '[{"path":"phamos/test_form.py","content":"def test_'
        )
        trailing = finished + "\n" + cut_off

        def run(body):
            block = MagicMock()
            block.type = "text"
            block.text = body
            response = MagicMock()
            response.stop_reason = "max_tokens"
            response.content = [block]
            client = MagicMock()
            client.messages.stream.return_value = _stream(response)
            anthropic = types.ModuleType("anthropic")
            anthropic.Anthropic = MagicMock(return_value=client)
            anthropic.APIStatusError = type("APIStatusError", (Exception,), {})
            anthropic.APIConnectionError = type("APIConnectionError", (Exception,), {})
            with patch.dict(sys.modules, {"anthropic": anthropic}):
                return script.call_implement("Save", "Clicking save", "Plan", "", [], "code")

        self.assertIsNone(script.parse_implementation(cut_off))
        self.assertFalse(script.json_fills_reply(trailing))
        kept = run(finished)
        self.assertEqual(kept["kind"], "no-change")
        self.assertEqual(kept["body"], "The sidebar shows it.")
        for body in (cut_off, trailing):
            failed = run(body)
            self.assertEqual(failed["kind"], "failed")
            self.assertIn("cut off", failed["body"])

    def test_a_prose_reply_is_asked_again_for_the_json_change(self):
        script = _ci_script()
        prose = "I cannot see TOUCH_TIME_SUBQUERY_SQL, so I will not write the file."
        change = (
            '{"kind":"change","title":"Add the chart","description":"Hours per ticket.",'
            '"notes":"Imported TOUCH_TIME_SUBQUERY_SQL. Its body was not in the excerpts.",'
            '"files":[{"path":"phamos/test_chart.py","content":"def test_chart():\\n    pass\\n"}]}'
        )
        blocks = []
        for body in (prose, change):
            block = MagicMock()
            block.type = "text"
            block.text = body
            response = MagicMock()
            response.stop_reason = "end_turn"
            response.content = [block]
            blocks.append(response)
        client = MagicMock()
        client.messages.stream.side_effect = [_stream(response) for response in blocks]
        anthropic = types.ModuleType("anthropic")
        anthropic.Anthropic = MagicMock(return_value=client)
        anthropic.APIStatusError = type("APIStatusError", (Exception,), {})
        anthropic.APIConnectionError = type("APIConnectionError", (Exception,), {})
        with patch.dict(sys.modules, {"anthropic": anthropic}):
            result = script.call_implement(
                "Chart", "Show hours", "Plan", "", [], "code",
                "Create phamos/time_per_ticket_chart.py.",
            )
        self.assertEqual(result["kind"], "change")
        self.assertIn("TOUCH_TIME_SUBQUERY_SQL", result["notes"])
        follow = client.messages.stream.call_args_list[1].kwargs["messages"]
        self.assertEqual(follow[2]["content"], script._JSON_ONLY)

    def test_joining_a_continuation_keeps_indentation_and_a_shared_quote(self):
        script = _ci_script()
        previous = '{\n    "content": "def ready():\\n    '
        piece = '    return 1\\n"}\n'
        joined = script._join_reply(previous, piece)
        self.assertEqual(joined, previous + piece)
        self.assertIn("\\n        return 1", joined)
        self.assertEqual(
            script._join_reply('{"kind":"change","title":"Show', '"the editor"}'),
            '{"kind":"change","title":"Show"the editor"}',
        )
        whole = '{"kind":"no-change","body":"Already there."}'
        self.assertEqual(script._join_reply(whole, whole), whole)
        self.assertEqual(script._join_reply("", piece), piece)
        self.assertEqual(script._join_reply(previous, ""), previous)

    def test_a_cut_off_reply_is_continued_and_the_developer_opens_the_merge_request(self):
        script = _ci_script()
        head = (
            '{"kind":"change","title":"Show the editor","description":"Why",'
            '"files":[{"path":"phamos/test_form.py","content":"def test_'
        )
        tail = 'form():\\n    pass\\n"}]}'
        plan = _plan_script().comment_body(3, "plan", "6", PLAN)
        gl = RecordingGitLab([{"id": 8, "body": plan, "system": False}])
        published = {}

        def publish(gitlab, **kwargs):
            published.update(kwargs)
            return {
                "iid": 15,
                "web_url": f"{PROJECT}/-/merge_requests/15",
                "title": kwargs["title"],
            }

        responses = []
        for body, reason in ((head, "max_tokens"), (tail, "end_turn")):
            block = MagicMock()
            block.type = "text"
            block.text = body
            response = MagicMock()
            response.stop_reason = reason
            response.content = [block]
            responses.append(response)
        client = MagicMock()
        client.messages.stream.side_effect = [_stream(response) for response in responses]
        anthropic = types.ModuleType("anthropic")
        anthropic.Anthropic = MagicMock(return_value=client)
        anthropic.APIStatusError = type("APIStatusError", (Exception,), {})
        anthropic.APIConnectionError = type("APIConnectionError", (Exception,), {})

        with (
            tempfile.TemporaryDirectory() as root,
            patch.dict(sys.modules, {"anthropic": anthropic}),
            patch.object(script, "run_git_publish", side_effect=publish),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "CI_COMMIT_REF_NAME": "develop"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, _issue())

        self.assertTrue(posted)
        self.assertEqual(client.messages.stream.call_count, 2)
        continued = client.messages.stream.call_args_list[1].kwargs["messages"]
        self.assertEqual(continued[1], {"role": "assistant", "content": head})
        self.assertEqual(continued[2]["content"], script._CONTINUE)
        self.assertEqual(published["branch"], "phamos/phamos#7_develop")
        self.assertEqual(
            published["files"],
            [{
                "action": "create",
                "file_path": "phamos/test_form.py",
                "content": "def test_form():\n    pass\n",
            }],
        )
        note = next(payload["body"] for path, payload in gl.posts if path == "/issues/7/notes")
        self.assertIn("kind=mr", note)
        self.assertIn("mr=15", note)
        self.assertEqual(gl.puts[0]["add_labels"], "mr ready for merge")

    def test_the_token_budget_grows_with_the_files_in_the_plan(self):
        script = _ci_script()
        one = "Files to change:\n- phamos/form.js\n"
        two = one + "- phamos/test_form.js\n"
        six = "".join(f"- phamos/part_{index}.py\n" for index in range(6))
        twelve = "".join(f"- phamos/part_{index}.py\n" for index in range(12))
        self.assertEqual(script.token_budget("No list here."), 6000)
        self.assertEqual(script.token_budget(one), 16000)
        self.assertEqual(script.token_budget(two), 32000)
        self.assertEqual(script.token_budget("Files to change:\n" + six), 96000)
        self.assertEqual(script.token_budget("Files to change:\n" + twelve), 192000)
        steps = (
            "## 3. Which files we change\n"
            "- Add the editor line in the form script.\n"
            "- Prove the empty case in the test.\n\n"
            "Files to change:\n- phamos/form.js\n"
        )
        self.assertEqual(script.plan_points(steps), ["phamos/form.js"])
        self.assertEqual(script.token_budget(steps), 16000)
        detailed = (
            "## 3. Which files we change\n"
            "- Create phamos/time_per_ticket_chart.py.\n"
            "It holds get_time_per_ticket. Hours are touch_seconds / 3600.\n"
            "- In phamos/gitlab_issue_dashboard.js, draw the chart.\n\n"
            "Reuse:\n"
            "- `TOUCH_TIME_SUBQUERY_SQL` in `gitlab_issue_dashboard.py` — returns touch_seconds.\n\n"
            "Files to change:\n- phamos/time_per_ticket_chart.py\n"
        )
        self.assertEqual(
            script.plan_points(detailed),
            [
                "Create phamos/time_per_ticket_chart.py. It holds get_time_per_ticket. Hours are touch_seconds / 3600.",
                "In phamos/gitlab_issue_dashboard.js, draw the chart.",
            ],
        )
        nested = (
            "## 3. Which files we change\n"
            "- Add the whitelisted get_time_per_ticket(projects, issue_scope, from_date, to_date).\n"
            "- Create phamos/time_per_ticket_chart.py.\n"
            "- It selects tickets with state closed and closed_at from from_date.\n"
            "- In phamos/gitlab_issue_dashboard.js, draw the chart.\n"
            "Reuse:\n"
            "- TOUCH_TIME_SUBQUERY_SQL in gitlab_issue_dashboard.py returns touch_seconds.\n"
        )
        points = script.plan_points(nested)
        self.assertEqual(len(points), 2)
        self.assertIn("Add the whitelisted get_time_per_ticket", points[0])
        self.assertIn("It selects tickets with state closed", points[0])
        self.assertNotIn("TOUCH_TIME_SUBQUERY_SQL", points[0])
        self.assertNotIn("TOUCH_TIME_SUBQUERY_SQL", points[1])

    def test_a_cut_off_reply_is_ignored_and_the_plan_opens_a_merge_request(self):
        script = _ci_script()
        body = (
            PLAN
            + "\n\nFiles to change:\n"
            + f"- {SOURCE}\n- {TEST}\n"
        )
        plan = _plan_script().comment_body(3, "plan", "6", body)
        failed = script.comment_body("failed", script.CUT_OFF_REPLY)
        gl = RecordingGitLab([
            {"id": 8, "body": plan, "system": False},
            {"id": 9, "body": failed, "system": False, "author": {"username": "project_3_bot"}},
        ])
        seen = {"points": []}

        def implement(*args, **kwargs):
            point = args[6] if len(args) > 6 else kwargs.get("point")
            seen["points"].append(point)
            seen["thread"] = args[3]
            seen["plan"] = args[2]
            change = _change()
            change["token_usage"] = {
                "allowed": script.TOKENS_PER_POINT,
                "input": 1000,
                "output": 2000 if point == SOURCE else 1400,
                "point": point,
            }
            return change

        published = {}

        def publish(gitlab, **kwargs):
            published.update(kwargs)
            return {
                "iid": 15,
                "web_url": f"{PROJECT}/-/merge_requests/15",
                "title": kwargs["title"],
            }

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", side_effect=implement),
            patch.object(script, "run_git_publish", side_effect=publish),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "CI_COMMIT_REF_NAME": "develop"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, _issue())

        self.assertTrue(posted)
        self.assertEqual(seen["points"], [SOURCE, TEST])
        self.assertNotIn(script.CUT_OFF_REPLY, seen["thread"])
        self.assertIn("Implementation plan", seen["plan"])
        self.assertEqual(script.token_budget(seen["plan"]), 32000)
        description = published["description"]
        self.assertIn("| Plan point | Allowed | Used |", description)
        self.assertIn(f"| {SOURCE} | 16,000 | 2,000 |", description)
        self.assertIn(f"| {TEST} | 16,000 | 1,400 |", description)
        self.assertIn("| Total | 32,000 | 3,400 |", description)
        self.assertIn("**Token use:**", description)
        self.assertIn(
            "This change used 3,400 output tokens of 32,000 allowed, and 2,000 input tokens.",
            description,
        )
        self.assertLess(description.index("**Further comments"), description.index("**Token use:**"))
        self.assertLess(description.index("**Token use:**"), description.index("| Plan point | Allowed | Used |"))
        self.assertLess(description.index("| Total |"), description.index("**Checklist:**"))
        self.assertEqual(gl.puts[0]["add_labels"], "mr ready for merge")

    def test_revision_needed_opens_a_new_merge_request(self):
        script = _ci_script()
        plan = _plan_script().comment_body(
            3, "plan", "6",
            PLAN + f"\n\nFiles to change:\n- {SOURCE}\n- {TEST}\n",
        )
        opened = script.comment_body(
            "mr",
            f"Opened !15: Show the chart\n{PROJECT}/-/merge_requests/15",
            "15",
        )
        feedback = (
            "On click of the graph, show a popup table like Touch Time, "
            "not the table of tasks under the chart.\n\n"
            "![chart](/uploads/chart.png)"
        )
        issue = _issue(labels=["Revision Needed", "phriend", "ready for bot"])
        branch = script.branch_name(issue)
        gl = RecordingGitLab(
            [
                {"id": 8, "body": plan, "system": False},
                {"id": 9, "body": opened, "system": False},
                {
                    "id": 10,
                    "body": feedback,
                    "system": False,
                    "author": {"username": "sonali.narkar"},
                },
            ],
            files={
                SOURCE: "function chart() {\n    showTable();\n}\n",
                TEST: "QUnit.test('chart', function() {});\n",
            },
            mrs=[
                {
                    "iid": 14,
                    "state": "closed",
                    "source_branch": branch,
                    "title": "First try",
                    "created_at": "2026-11-01T00:00:00Z",
                    "web_url": f"{PROJECT}/-/merge_requests/14",
                },
                {
                    "iid": 15,
                    "state": "opened",
                    "source_branch": branch,
                    "title": "Show the chart",
                    "description": "Draws a table under the chart.",
                    "created_at": "2026-12-01T00:00:00Z",
                    "web_url": f"{PROJECT}/-/merge_requests/15",
                },
            ],
            branches={branch},
            changes={
                "15": [
                    {"new_path": SOURCE, "diff": "@@ showTable"},
                    {"new_path": TEST, "diff": "@@ test"},
                ],
            },
        )
        seen = {}

        def implement(*args, **kwargs):
            seen["revision"] = kwargs.get("revision")
            seen["images"] = args[4]
            seen["code"] = args[5]
            seen["require_test"] = kwargs.get("require_test")
            return {
                "kind": "change",
                "title": "Open the ticket list in a popup",
                "description": "A click on a bar opens the same popup Touch Time uses.",
                "key_changes": [f"In {SOURCE}, open a popup instead of the table under the chart."],
                "testing": ["The test fails when a click renders the table under the chart."],
                "screenshots": "Look at the popup that opens from a bar.",
                "notes": "Followed the latest comment.",
                "files": [{
                    "path": SOURCE,
                    "edits": [{"old": "showTable();", "new": "showPopup();"}],
                }],
                "token_usage": {"allowed": 16000, "input": 4000, "output": 1500},
            }

        published = {}

        def publish(_gl, **kwargs):
            published.update(kwargs)
            return {
                "iid": 21,
                "web_url": f"{PROJECT}/-/merge_requests/21",
                "title": kwargs["title"],
            }

        gl.download = lambda url: ("image/png", b"png")

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", side_effect=implement),
            patch.object(script, "visible_labels", return_value=[]),
            patch.object(script, "run_git_publish", side_effect=publish),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "CI_COMMIT_REF_NAME": "develop"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, issue)

        self.assertTrue(posted)
        self.assertIn("What still has to change", seen["revision"])
        self.assertIn("popup table like Touch Time", seen["revision"])
        self.assertIn("sonali.narkar:", seen["revision"])
        self.assertIn("!15", seen["revision"])
        self.assertNotIn("!14", seen["revision"])
        self.assertEqual(seen["images"], [("image/png", b"png")])
        self.assertIn("showTable", seen["code"])
        self.assertFalse(seen["require_test"])
        self.assertEqual(published["branch"], f"{branch}_revision_15")
        self.assertEqual(published["start"], branch)
        self.assertIn("showPopup();", published["files"][0]["content"])
        description = published["description"]
        for heading in (
            "## Description",
            "**Key changes:**",
            "**Related issue(s)/ticket(s):**",
            "**Testing done:**",
            "**Screenshots & GIFs (if applicable):**",
            "**Further comments/notes (optional):**",
            "**Checklist:**",
            "**Token use:**",
        ):
            self.assertIn(heading, description)
        self.assertIn("This revises !15", description)
        self.assertIn("| Revision of !15 | 16,000 | 1,500 |", description)
        self.assertIn(
            "This change used 1,500 output tokens of 16,000 allowed, and 4,000 input tokens.",
            description,
        )
        self.assertLess(description.index("**Further comments"), description.index("**Token use:**"))
        self.assertLess(description.index("**Token use:**"), description.index("**Checklist:**"))
        note = next(payload["body"] for path, payload in gl.posts if path.endswith("/notes"))
        self.assertIn("!21", note)
        self.assertIn("revises !15", note)
        self.assertEqual(gl.puts[0]["add_labels"], "mr ready for merge")
        self.assertIn("Revision Needed", gl.puts[0]["remove_labels"])

    def test_a_revision_finds_the_page_named_on_the_screenshot(self):
        script = _ci_script()
        self.assertEqual(
            script._labels_from_reply('{"labels":["Hand in for Vote","Start writing"]}'),
            ["Hand in for Vote", "Start writing"],
        )
        plan = _plan_script().comment_body(3, "plan", "6", PLAN)
        opened = script.comment_body("mr", "Opened !15: Add delete\n" + PROJECT + "/-/merge_requests/15", "15")
        issue = _issue(labels=["Revision Needed", "phriend", "ready for bot"])
        branch = script.branch_name(issue)
        gl = RecordingGitLab(
            [
                {"id": 8, "body": plan, "system": False},
                {"id": 9, "body": opened, "system": False},
                {
                    "id": 4,
                    "body": "Earlier screen.\n\n![old](/uploads/old.png)",
                    "system": False,
                    "author": {"username": "sonali.narkar"},
                },
                {
                    "id": 10,
                    "body": "The button is not visible.\n\n![idea](/uploads/idea.png)",
                    "system": False,
                    "author": {"username": "sonali.narkar"},
                },
            ],
            mrs=[{
                "iid": 15,
                "state": "opened",
                "source_branch": branch,
                "title": "Add delete",
                "description": "API only.",
                "created_at": "2026-12-01T00:00:00Z",
                "web_url": f"{PROJECT}/-/merge_requests/15",
            }],
            branches={branch},
        )
        downloaded = []

        def download(url):
            downloaded.append(url)
            return ("image/png", b"png")

        gl.download = download
        seen = {}

        def implement(*args, **kwargs):
            seen["code"] = args[5]
            seen["revision"] = kwargs.get("revision")
            return {
                "kind": "change",
                "title": "Show Delete on the open idea",
                "description": "The open idea has a Delete button.",
                "files": [{
                    "path": "phamos/api/test_idea_detail_delete.py",
                    "content": "def test_delete():\n    pass\n",
                }],
                "token_usage": {"allowed": 16000, "input": 100, "output": 100},
            }

        def publish(_gl, **kwargs):
            return {"iid": 22, "web_url": f"{PROJECT}/-/merge_requests/22", "title": kwargs["title"]}

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", side_effect=implement),
            patch.object(script, "visible_labels", return_value=["Hand in for Vote", "Start writing"]),
            patch.object(script, "run_git_publish", side_effect=publish),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "CI_COMMIT_REF_NAME": "develop"}),
        ):
            page = os.path.join(root, "personal_frontend", "src", "views")
            os.makedirs(page)
            with open(os.path.join(page, "IdeaDetail.vue"), "w", encoding="utf-8") as handle:
                handle.write("<template>\n<button>Hand in for Vote</button>\n<button>Start writing</button>\n</template>\n")
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, issue)

        self.assertTrue(posted)
        self.assertTrue(all(url.endswith("/idea.png") for url in downloaded))
        self.assertIn("personal_frontend/src/views/IdeaDetail.vue", seen["code"])
        self.assertIn("Hand in for Vote", seen["code"])
        self.assertIn("Do not add a new component that no page imports.", seen["revision"])

    def test_revision_needed_without_a_merge_request_fails(self):
        script = _ci_script()
        gl = RecordingGitLab([])
        with (
            patch.object(script, "call_implement", side_effect=AssertionError("should not call")),
            patch.dict(os.environ, {"CI_COMMIT_REF_NAME": "develop"}),
        ):
            posted = script.implement_issue(gl, _issue(labels=["Revision Needed", "phriend", "ready for bot"]))

        self.assertTrue(posted)
        note = next(payload["body"] for path, payload in gl.posts if path.endswith("/notes"))
        self.assertIn("no merge request to revise", note)
        self.assertEqual(gl.puts[0]["add_labels"], "implement-failed")
        self.assertIn("Revision Needed", gl.puts[0]["remove_labels"])

    def test_a_merged_merge_request_is_revised_on_the_target_branch(self):
        script = _ci_script()
        opened = script.comment_body(
            "mr",
            f"Opened !1506: Show the chart\n{PROJECT}/-/merge_requests/1506",
            "1506",
        )
        feedback = (
            "On click of the graph, show a popup table like Touch Time, "
            "not the table of tasks under the chart."
        )
        issue = _issue(labels=["Revision Needed", "phriend", "ready for bot"])
        old_branch = script.branch_name(issue)
        gl = RecordingGitLab(
            [
                {"id": 9, "body": opened, "system": False},
                {
                    "id": 10,
                    "body": feedback,
                    "system": False,
                    "author": {"username": "sonali.narkar"},
                },
            ],
            files={SOURCE: "function chart() {\n    showTable();\n}\n"},
            mrs=[{
                "iid": 1506,
                "state": "merged",
                "source_branch": old_branch,
                "target_branch": "develop",
                "title": "Show the chart",
                "description": "Draws a table under the chart.",
                "sha": "headsha",
                "diff_refs": {"base_sha": "basesha", "head_sha": "headsha"},
                "web_url": f"{PROJECT}/-/merge_requests/1506",
                "created_at": "2026-12-01T00:00:00Z",
            }],
            compares={
                ("basesha", "headsha"): [
                    {"new_path": SOURCE},
                    {"new_path": TEST},
                ],
            },
        )
        seen = {}

        def implement(*args, **kwargs):
            seen["revision"] = kwargs.get("revision")
            seen["code"] = args[5]
            seen["require_test"] = kwargs.get("require_test")
            return {
                "kind": "change",
                "title": "Open the ticket list in a popup",
                "description": "A click on a bar opens the same popup Touch Time uses.",
                "key_changes": ["Open a popup instead of the table under the chart."],
                "testing": ["The existing test fails when a click renders the table under the chart."],
                "screenshots": "Look at the popup that opens from a bar.",
                "notes": "The merged merge request already has the test.",
                "files": [{
                    "path": SOURCE,
                    "edits": [{"old": "showTable();", "new": "showPopup();"}],
                }],
                "token_usage": {"allowed": 16000, "input": 4000, "output": 1500},
            }

        published = {}

        def publish(_gl, **kwargs):
            published.update(kwargs)
            return {
                "iid": 1510,
                "web_url": f"{PROJECT}/-/merge_requests/1510",
                "title": kwargs["title"],
            }

        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(script, "call_implement", side_effect=implement),
            patch.object(script, "run_git_publish", side_effect=publish),
            patch.dict(os.environ, {"AI_ISSUE_REPO": root, "CI_COMMIT_REF_NAME": "develop"}),
        ):
            script.analysis()._SOURCE_CACHE = None
            posted = script.implement_issue(gl, issue)

        self.assertTrue(posted)
        self.assertFalse(seen["require_test"])
        self.assertIn("already merged", seen["revision"])
        self.assertIn("showTable", seen["code"])
        self.assertIn(SOURCE, seen["revision"])
        self.assertEqual(published["start"], "develop")
        self.assertEqual(published["branch"], f"{old_branch}_revision_1506")
        self.assertIn("showPopup();", published["files"][0]["content"])
        self.assertIn("already merged", published["description"])
        self.assertIn("**Token use:**", published["description"])
        note = next(payload["body"] for path, payload in gl.posts if path.endswith("/notes"))
        self.assertIn("!1510", note)
        self.assertIn("revises !1506", note)

    def test_a_revision_accepts_a_function_sized_edit(self):
        script = _ci_script()
        old = "function renderTimePerTicketTable() {\n" + ("    row();\n" * 200)
        new = old.replace("row();", "popup();", 1)
        payload = {
            "kind": "change",
            "title": "Open the ticket list in a popup",
            "description": "A click opens the popup.",
            "files": [{
                "path": "phamos/gitlab_issue_dashboard.js",
                "edits": [{"old": old, "new": new}],
            }],
        }
        text = json.dumps(payload)
        self.assertGreater(len(old), script.MAX_EDIT_CHARS)
        self.assertLess(len(old), script.REVISION_EDIT_CHARS)
        self.assertIsNone(script.parse_implementation(text, require_test=False))
        parsed = script.parse_implementation(
            text, require_test=False, max_edit_chars=script.REVISION_EDIT_CHARS,
        )
        self.assertEqual(parsed["files"][0]["edits"][0]["new"], new)
        reason = script.explain_reply(text, require_test=False)
        self.assertIn("longer than 2000 characters", reason)

    def test_a_revision_excerpt_includes_the_table_function(self):
        script = _ci_script()
        filler = "\n".join(f"let line{index} = 1;" for index in range(400))
        source = filler + "\nrenderTimePerTicketTable() {\n    showTable();\n}\n"
        gl = RecordingGitLab([], files={"phamos/dashboard.js": source})
        text = script.merge_request_file_text(
            gl,
            ["phamos/dashboard.js"],
            "develop",
            "show a popup table like Touch Time",
        )
        self.assertIn("renderTimePerTicketTable", text)
        self.assertIn("showTable", text)
        self.assertNotIn("let line0 = 1;", text)
