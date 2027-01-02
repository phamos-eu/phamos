# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Issues for links on published documentation pages the website can't follow (phamos/phamos#2047).

Run with
    bench --site <site> run-tests --module phamos.tests.test_bookstack_broken_links
"""

from unittest.mock import patch

import frappe
from frappe.desk.form.assign_to import _add as REAL_ASSIGN
from phamos.tests.compat import FrappeTestCase

from phamos.bookstack_integration import broken_links as job
from phamos.bookstack_integration.broken_links import REF_DOCTYPE, _listed, check_links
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
			frappe.get_doc({"doctype": "Project", "project_name": PROJECT,
				"project_owner": "Administrator"}).insert(ignore_permissions=True)  # owner: mandatory custom field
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
		p = patch("frappe.desk.form.assign_to._add", side_effect=lambda args, **kwargs: self.assigned.append(args))
		p.start()
		self.addCleanup(p.stop)
		self.logged = []  # Error Log rows would survive the rollback
		p = patch.object(job.frappe, "log_error", side_effect=lambda title=None, message=None: self.logged.append((title, message)))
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
		self.assertEqual(set(_listed(issue.description)), {
			f"{BASE}/books/hb-links/page/geloescht", f"{BASE}/link/999", f"{BASE}/books/hb-links-alt/page/nur-alt"})
		self.assertIn(f"{BASE}/books/hb-links/page/mit-links/edit", issue.description, "edit link first")
		self.assertNotIn("<th", issue.description, "Desk's editor would run the headings together")
		self.assertEqual(issue.description.count("<tr"), 4, "headings and one row per link")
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

		self.assertEqual(set(_listed(frappe.db.get_value("Issue", issue, "description"))),
			{f"{BASE}/books/hb-links-alt/page/nur-alt"})
		comments = self._comments(issue)
		self.assertEqual(len(comments), 1)
		self.assertIn("2", comments[0])

	def test_a_renamed_issue_is_still_the_jobs_and_keeps_its_name(self):
		self._enable()
		check_links(None, INSTANCE)
		issue = frappe.get_doc("Issue", self._issues()[0].name)
		issue.subject = "Anna: Kontenrahmen"  # without the "[Docs]" the job wrote
		issue.save(ignore_permissions=True)
		frappe.db.set_value("Bookstack Page", self.page, "html", self._html(dead=False))
		check_links(None, INSTANCE)

		issues = self._issues()
		self.assertEqual([i.name for i in issues], [issue.name], "no second Issue for the page")
		self.assertEqual(set(_listed(issues[0].description)), {f"{BASE}/books/hb-links-alt/page/nur-alt"})
		self.assertEqual(issues[0].subject, "Anna: Kontenrahmen")

		frappe.db.set_value("Bookstack Page", self.page, "html", self._html(dead=False, unpublished=False))
		check_links(None, INSTANCE)
		self.assertEqual([(i.subject, i.status) for i in self._issues()], [("Anna: Kontenrahmen", "Closed")])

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

	def _second_page(self):
		return self._insert("Bookstack Page", 102, title="Zweite Seite", slug="zweite", book=self.book,
			url=f"{BASE}/books/hb-links/page/zweite", html=self._html())

	def test_one_failing_page_does_not_stop_the_others(self):
		self._enable()
		frappe.db.set_value("User", OWNER, "language", "de")
		check_links(None, INSTANCE)
		first = self._issues()[0]
		second = self._second_page()
		left = self._insert("Bookstack Page", 103, title="Dritte Seite", slug="dritte", book=self.book, html=self._html())
		check_links(None, INSTANCE)
		frappe.db.set_value("Bookstack Page", self.page, "html", self._html(dead=False))
		frappe.db.set_value("Bookstack Page", second, "html", self._html(dead=False))
		frappe.db.set_value("Bookstack Page", left, "html", None)  # its Issue closes in the pass after the pages

		add_comment = frappe.model.document.Document.add_comment

		def fail_for_the_first(doc, *args, **kwargs):
			if doc.name == first.name:
				raise frappe.ValidationError("no comment")
			return add_comment(doc, *args, **kwargs)

		with patch.object(frappe.model.document.Document, "add_comment", fail_for_the_first):
			self.assertEqual(check_links(None, INSTANCE), 2)

		self.assertEqual(self._issues()[0].description, first.description, "undone as a whole, not half written")
		self.assertEqual([title for title, _message in self.logged], [f"Bookstack broken links: {self.page}"])
		self.assertEqual(frappe.local.lang, "en", "a failure doesn't leave the owner's language behind")
		self.assertIn("no comment", self.logged[0][1], "with the reason")
		others = {i.phriend_ref_docname: i for i in frappe.get_all("Issue", fields=["phriend_ref_docname", "status", "description"],
			filters={"phriend_ref_doctype": REF_DOCTYPE, "phriend_ref_docname": ["in", [second, left]]})}
		self.assertEqual(len(_listed(others[second].description)), 1, "the next page is still updated")
		self.assertEqual(others[left].status, "Closed", "and the Issues of pages that left are still closed")

		check_links(None, INSTANCE)
		self.assertEqual(len(_listed(self._issues()[0].description)), 1, "the next sync tries it again")

	def test_an_owner_who_cannot_be_assigned_does_not_cost_the_page_its_issue(self):
		self._enable()
		with patch("frappe.desk.form.assign_to._add", side_effect=frappe.ValidationError("disabled")):
			self.assertEqual(check_links(None, INSTANCE), 1)
		self.assertEqual([i.status for i in self._issues()], ["Open"])
		self.assertEqual([title for title, _message in self.logged],
			[f"Bookstack broken links: {self._issues()[0].name} not assigned"])

	def test_the_owner_is_assigned_when_someone_without_issue_rights_starts_the_sync(self):
		self._enable()
		starter = "bs-broken-links-starter@example.com"
		user = frappe.get_doc({"doctype": "User", "email": starter, "first_name": "Starter", "send_welcome_email": 0})
		user.append_roles("Bookstack User")
		user.insert(ignore_permissions=True)
		self.addCleanup(frappe.set_user, frappe.session.user)
		frappe.set_user(starter)
		self.assertFalse(frappe.has_permission("Issue", "read"))
		with patch("frappe.desk.form.assign_to._add", REAL_ASSIGN), \
				patch("frappe.desk.form.assign_to.notify_assignment"):
			check_links(None, INSTANCE)
		self.assertEqual(self.logged, [])
		self.assertEqual(frappe.get_all("ToDo", filters={"reference_type": "Issue",
			"reference_name": self._issues()[0].name}, pluck="allocated_to"), [OWNER])
		self.assertTrue(frappe.has_permission("Issue", "read", doc=self._issues()[0].name, user=OWNER), "and can open it")

	def test_a_job_out_of_time_stops_the_step(self):
		from phamos.bookstack_integration.sync import _JOB_TIMEOUT

		self._enable()
		with patch.object(job, "_create_issue", side_effect=_JOB_TIMEOUT("time is up")):
			self.assertRaises(_JOB_TIMEOUT, check_links, None, INSTANCE)
		with patch("frappe.desk.form.assign_to._add", side_effect=_JOB_TIMEOUT("time is up")):
			self.assertRaises(_JOB_TIMEOUT, check_links, None, INSTANCE)

	def test_what_to_do_and_link_text_stay_right_without_a_comment(self):
		self._enable()
		check_links(None, INSTANCE)
		issue = self._issues()[0]
		old = f"{BASE}/books/hb-links-alt/page/nur-alt"
		self.assertEqual(_listed(issue.description)[old], ("alt", "unpublished"))

		frappe.db.delete("Bookstack Page", {"instance": INSTANCE, "bookstack_id": 200})  # deleted in BookStack
		check_links(None, INSTANCE)
		self.assertEqual(_listed(self._issues()[0].description)[old], ("alt", "deleted"))

		odd = 'Größe &lt; 5 &amp; "mehr"&nbsp; <b>fett</b>'  # escaped, re-formatted by Frappe and read back
		frappe.db.set_value("Bookstack Page", self.page, "html", self._html().replace(">alt<", f">{odd}<"))
		check_links(None, INSTANCE)
		self.assertEqual(_listed(self._issues()[0].description)[old], ('Größe < 5 & "mehr" fett', "deleted"))
		self.assertEqual(self._comments(issue.name), [], "no link is new or fixed")

		with patch.object(job, "_description", side_effect=AssertionError("written again")):
			check_links(None, INSTANCE)
		self.assertEqual(self.logged, [], "the odd text reads back as it was")

	def test_the_issue_is_in_the_owners_language_else_in_the_sites(self):
		"""A background job runs in English, whatever the site and the user are set to."""
		self._enable()
		get_default = frappe.db.get_default
		with patch.object(job, "_", side_effect=lambda text: f"{frappe.local.lang.upper()} {text}"), \
				patch.object(frappe.db, "get_default", side_effect=lambda key, *args: "fr" if key == "lang" else get_default(key, *args)):
			frappe.db.set_value("User", OWNER, "language", "de")
			check_links(None, INSTANCE)
			issue = self._issues()[0]
			self.assertIn("DE Broken links", issue.subject)
			self.assertIn("DE What to do", issue.description)
			self.assertEqual(frappe.local.lang, "en", "the rest of the sync keeps its language")

			frappe.db.set_value("User", OWNER, "language", None)
			check_links(None, INSTANCE)
			self.assertEqual(self._issues()[0].description, issue.description, "another language is no change of the links")
			self.assertEqual(self._comments(issue.name), [])

			frappe.db.set_value("Bookstack Page", self.page, "html", self._html(dead=False))
			check_links(None, INSTANCE)
			self.assertIn("FR What to do", self._issues()[0].description)
			self.assertIn("FR Broken links", self._comments(issue.name)[0])

			frappe.db.set_value("User", OWNER, "language", "de")
			frappe.db.set_value("Bookstack Page", self.page, "html", None)  # the pass that closes
			check_links(None, INSTANCE)
			self.assertEqual(len([c for c in self._comments(issue.name) if "DE The page" in c]), 1)

	def test_a_list_saved_by_a_person_is_left_until_a_link_changes(self):
		self._enable()
		check_links(None, INSTANCE)
		issue = self._issues()[0]
		rows = "".join(f'<tr><td>note</td><td><a href="{href}">x</a></td><td>mine</td></tr>' for href in _listed(issue.description))
		mine = f"<p>I ask Anna.</p><table>{rows}</table>"  # no tbody and no kinds, as another editor may save it
		frappe.db.set_value("Issue", issue.name, "description", mine)
		check_links(None, INSTANCE)
		self.assertEqual(self._issues()[0].description, mine)
		self.assertEqual(self._comments(issue.name), [])

		frappe.db.set_value("Bookstack Page", self.page, "html", self._html(dead=False))
		check_links(None, INSTANCE)
		self.assertEqual(len(_listed(self._issues()[0].description)), 1)
		self.assertEqual(len(self._comments(issue.name)), 1)

	def test_the_issue_assistant_leaves_these_issues_alone(self):
		from phamos.ai_agents.agents import issue as assistant

		doc = frappe.new_doc("Issue")
		doc.flags.skip_issue_assistant = True
		with patch.object(assistant.frappe, "get_cached_doc", side_effect=AssertionError("settings read")):
			assistant.on_issue_insert(doc)  # returns before reading the settings

	def test_a_persons_own_report_on_the_page_is_left_alone(self):
		self._enable()
		here = {"phriend_ref_docname": self.page, "phriend_reported_by": OWNER}
		reports = {
			"as Phriend writes it": {**here, "phriend_type": "Bug"},
			"Report Type emptied in Desk": here,
			"from another system, Report Type emptied": {"phriend_source_system": "develop"},  # no document, no user here
		}
		for case, values in reports.items():
			report = frappe.get_doc({"doctype": "Issue", "subject": "[Bug] Typo on this page",
				"description": "<p>mine</p>", "phriend_ref_doctype": REF_DOCTYPE, **values})
			report.flags.skip_issue_assistant = True
			reports[case] = report.insert(ignore_permissions=True)
		check_links(None, INSTANCE)
		self.assertEqual(len(self._issues()), 3, "the job opens its own next to the two on this page")
		frappe.db.set_value("Bookstack Page", self.page, "html", "")  # page leaves the website
		check_links(None, INSTANCE)
		self.assertEqual(len(self._issues("Closed")), 1, "only the job's own")

		for case, report in reports.items():
			with self.subTest(case):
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
