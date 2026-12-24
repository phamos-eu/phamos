# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Issues for links on published documentation pages the website can't follow (phamos/phamos#2047).

Run with
    bench --site <site> run-tests --module phamos.tests.test_bookstack_broken_links
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.bookstack_integration.broken_links import REF_DOCTYPE, _listed_targets, check_links
from phamos.web_profile import docs

INSTANCE = "BS Broken Links Test"
BASE = "https://doku-links.example.test"
PROJECT = "BS Broken Links Project"
OWNER = "bs-broken-links-owner@example.com"


class TestBookstackBrokenLinks(FrappeTestCase):
	def setUp(self):
		frappe.db.savepoint("bs_broken_links")
		frappe.get_doc({
			"doctype": "Bookstack Configuration", "title": INSTANCE, "enabled": 1,
			"instance_url": BASE, "token_id": "id", "token_secret": "secret",
		}).insert(ignore_permissions=True)
		if not frappe.db.exists("Project", {"project_name": PROJECT}):
			frappe.get_doc({"doctype": "Project", "project_name": PROJECT}).insert(ignore_permissions=True)
		self.project = frappe.db.get_value("Project", {"project_name": PROJECT})
		if not frappe.db.exists("User", OWNER):
			frappe.get_doc({"doctype": "User", "email": OWNER, "first_name": "Owner", "send_welcome_email": 0}).insert(
				ignore_permissions=True)
		self._insert("Bookstack User", 7, full_name="Owner", email=OWNER, erpnext_user=OWNER)
		self.book = self._insert("Bookstack Book", 1, title="Handbuch", slug="hb-links", publish_on_website=1,
			url=f"{BASE}/books/hb-links")
		self.old = self._insert("Bookstack Book", 2, title="Handbuch v13", slug="hb-links-alt")
		self._insert("Bookstack Page", 100, title="Ziel", slug="ziel", book=self.book, html="<p>Ziel</p>",
			url=f"{BASE}/books/hb-links/page/ziel")
		self._insert("Bookstack Page", 200, title="Nur alt", slug="nur-alt", book=self.old)
		self.page = self._insert("Bookstack Page", 101, title="Seite mit Links", slug="mit-links", book=self.book,
			owned_by="7", url=f"{BASE}/books/hb-links/page/mit-links", html=self._html(dead=True))
		docs.clear_cache()
		self.assigned = []
		p = patch("frappe.desk.form.assign_to.add", side_effect=lambda args: self.assigned.append(args))
		p.start()
		self.addCleanup(p.stop)

	def tearDown(self):
		frappe.db.rollback(save_point="bs_broken_links")
		docs.clear_cache()

	def _insert(self, doctype, bookstack_id, **values):
		doc = frappe.get_doc({"doctype": doctype, "instance": INSTANCE, "bookstack_id": bookstack_id, **values})
		doc.insert(ignore_permissions=True)
		return doc.name

	def _html(self, dead=True, unpublished=True):
		html = (f'<p><a href="{BASE}/books/hb-links/page/ziel">gut</a>'
			f'<a href="https://frappe.io">extern</a><a href="{BASE}/search?term=x">Suche</a>')
		if dead:
			html += f'<a href="{BASE}/books/hb-links/page/geloescht">weg</a><a href="{BASE}/link/999">Permalink weg</a>'
		if unpublished:
			html += f'<a href="{BASE}/books/hb-links-alt/page/nur-alt#bkmrk-x">alt</a>'
		return html + "</p>"

	def _issues(self, status=None):
		filters = {"phriend_ref_doctype": REF_DOCTYPE, "phriend_ref_docname": self.page}
		if status:
			filters["status"] = status
		return frappe.get_all("Issue", filters=filters, fields=["name", "status", "project", "subject", "description"])

	def _comments(self, issue):
		return frappe.get_all("Comment", filters={"reference_doctype": "Issue", "reference_name": issue,
			"comment_type": "Comment"}, pluck="content")

	def _enable(self):
		frappe.db.set_value("Bookstack Configuration", INSTANCE, "issue_project", self.project)

	def test_off_without_an_issue_project(self):
		self.assertEqual(check_links(None, INSTANCE), "off")
		self.assertEqual(self._issues(), [])

	def test_one_issue_per_page_with_each_broken_link_and_what_to_do(self):
		self._enable()
		self.assertEqual(check_links(None, INSTANCE), 1)

		issues = self._issues()
		self.assertEqual(len(issues), 1)
		issue = issues[0]
		self.assertEqual(issue.project, self.project)
		self.assertIn("Seite mit Links", issue.subject)
		self.assertEqual(_listed_targets(issue.description), {
			f"{BASE}/books/hb-links/page/geloescht", f"{BASE}/link/999", f"{BASE}/books/hb-links-alt/page/nur-alt"})
		self.assertIn(f"{BASE}/books/hb-links/page/mit-links/edit", issue.description, "edit link first")
		self.assertNotIn("frappe.io", issue.description, "other sites are no doc links")
		self.assertNotIn("/search", issue.description, "BookStack's own pages are no doc links")
		self.assertEqual(issue.description.count("deleted in BookStack") + issue.description.count("gelöscht"), 2)
		self.assertEqual([a["assign_to"] for a in self.assigned], [[OWNER]], "assigned to the page owner")

	def test_a_rerun_without_changes_is_silent(self):
		self._enable()
		check_links(None, INSTANCE)
		issue = self._issues()[0].name
		check_links(None, INSTANCE)
		self.assertEqual(len(self._issues()), 1)
		self.assertEqual(self._comments(issue), [])

	def test_a_fixed_link_updates_the_list_with_one_comment(self):
		self._enable()
		check_links(None, INSTANCE)
		issue = self._issues()[0].name
		frappe.db.set_value("Bookstack Page", self.page, "html", self._html(dead=False))
		check_links(None, INSTANCE)

		self.assertEqual(_listed_targets(frappe.db.get_value("Issue", issue, "description")),
			{f"{BASE}/books/hb-links-alt/page/nur-alt"})
		comments = self._comments(issue)
		self.assertEqual(len(comments), 1)
		self.assertIn("2", comments[0])

	def test_all_links_fixed_closes_the_issue(self):
		self._enable()
		check_links(None, INSTANCE)
		frappe.db.set_value("Bookstack Page", self.page, "html", self._html(dead=False, unpublished=False))
		self.assertEqual(check_links(None, INSTANCE), 0)
		self.assertEqual(self._issues("Closed")[0].status, "Closed")
		self.assertEqual(self._issues("Open"), [])

	def test_a_closed_issue_is_not_reopened_but_a_new_one_opens(self):
		self._enable()
		check_links(None, INSTANCE)
		frappe.db.set_value("Bookstack Page", self.page, "html", self._html(dead=False, unpublished=False))
		check_links(None, INSTANCE)
		frappe.db.set_value("Bookstack Page", self.page, "html", self._html(dead=True, unpublished=False))
		check_links(None, INSTANCE)
		self.assertEqual(sorted(i.status for i in self._issues()), ["Closed", "Open"])

	def test_a_page_that_leaves_the_website_closes_its_issue(self):
		self._enable()
		check_links(None, INSTANCE)
		frappe.db.set_value("Bookstack Page", self.page, "html", None)  # unpublished: the copy is cleared
		check_links(None, INSTANCE)
		self.assertEqual([i.status for i in self._issues()], ["Closed"])

	def test_the_issue_assistant_leaves_these_issues_alone(self):
		from phamos.ai_agents.agents import issue as assistant

		doc = frappe.new_doc("Issue")
		doc.flags.skip_issue_assistant = True
		with patch.object(assistant.frappe, "get_cached_doc", side_effect=AssertionError("settings read")):
			assistant.on_issue_insert(doc)  # returns before reading the settings

	def test_a_persons_own_report_on_the_page_is_left_alone(self):
		self._enable()
		report = frappe.get_doc({"doctype": "Issue", "subject": "Typo on this page", "description": "<p>mine</p>",
			"phriend_ref_doctype": REF_DOCTYPE, "phriend_ref_docname": self.page})
		report.flags.skip_issue_assistant = True
		report.insert(ignore_permissions=True)
		check_links(None, INSTANCE)
		frappe.db.set_value("Bookstack Page", self.page, "html", "")  # page leaves the website
		check_links(None, INSTANCE)

		report.reload()
		self.assertEqual(report.description, "<p>mine</p>")
		self.assertNotEqual(report.status, "Closed")
		self.assertEqual(self._comments(report.name), [])

	def test_unknown_targets_are_not_called_deleted_when_the_sync_leaves_things_out(self):
		self._enable()
		config = frappe.get_doc("Bookstack Configuration", INSTANCE)
		config.append("sync_exclusions", {"item_type": "Book", "bookstack_id": 3})
		config.save(ignore_permissions=True)
		check_links(None, INSTANCE)

		description = self._issues()[0].description
		self.assertNotIn("Target deleted in BookStack", description)
		self.assertEqual(description.count("left out of the sync") + description.count("ausgenommen"), 2)

	def test_the_sync_runs_the_check_after_the_website_copy(self):
		from phamos.bookstack_integration import sync

		steps = list(sync.SYNC_STEPS)
		self.assertEqual(steps[steps.index("content") + 1], "links")
