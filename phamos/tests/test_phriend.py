"""Phriend: a desk report becomes an Issue with a ToDo; a triaged Issue becomes a GitLab issue (phamos/phamos#1850).
bench --site <site> run-tests --module phamos.tests.test_phriend
"""

import base64
import json
import io
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase
from PIL import Image

from phamos.phriend import api, setup, shortcut
from phamos.phriend import events as phriend_events
from phamos.phriend import feedback as phriend_feedback
from phamos.phriend import quiet as phriend_quiet
from phamos.phriend import voice as phriend_voice
from phamos.phriend.boot import boot_session, phriend_boot
from phamos.www.spa_boot import get_spa_boot

# a 1x1 PNG
PNG = "data:image/png;base64," + base64.b64encode(
	bytes.fromhex(
		"89504e470d0a1a0a0000000d4948445200000001000000010806000000"
		"1f15c4890000000d49444154789c6360000002000100e221bc330000000049454e44ae426082"
	)
).decode()


def png(color):
	"""A small PNG of one colour: Frappe stores files with the same content once, under one URL."""
	buffer = io.BytesIO()
	Image.new("RGB", (2, 2), color).save(buffer, format="PNG")
	return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


GITLAB_IMPLEMENTATION = "PHRIEND-TEST-2167"


def response(status=200, json=None):
	r = MagicMock()
	r.ok = status < 400
	r.status_code = status
	r.json.return_value = json or {}
	return r


@patch("frappe.enqueue")
class TestPhriend(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		setup.after_migrate()

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("phriend_test")
		self.set_settings(enabled=1, allowed_role="System Manager", assign_to=None, default_project=None, quiet_mode=0, one_voice=0, bubbles_per_day=1, events=0, easter_eggs=0,
			rate_fixes=0, battle_tested_weeks=6, anonymous_feedback=0,
			warning_role="System Manager", warn_ai_run_failed=1, warn_email_failed=1, warn_gitlab_sync_failed=1,
			gitlab_url="https://git.example.com", gitlab_project="phamos/phamos", gitlab_labels="phriend")
		# the synced GitLab Labels a GitLab issue may use (#2258)
		for label in ("phriend", "bug", "Ready for Dev"):
			if not frappe.db.exists("GitLab Labels", label):
				frappe.get_doc({"doctype": "GitLab Labels", "name1": label}).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="phriend_test")
		frappe.clear_document_cache("Phriend Settings", "Phriend Settings")

	def set_settings(self, **values):
		if "gitlab_token" in values and not values["gitlab_token"]:
			# a token saved in the form lives encrypted in __Auth; drop it for this test (rolled back after)
			frappe.db.delete("__Auth", {"doctype": "Phriend Settings", "fieldname": "gitlab_token"})
		frappe.db.set_single_value("Phriend Settings", values)
		frappe.clear_document_cache("Phriend Settings", "Phriend Settings")

	def report(self, **kwargs):
		# User "Administrator" always exists; any document works
		args = {"title": "Totals are wrong", "comment": "Line 2 shows 0", "report_type": "Bug",
			"priority": "Urgent", "route": "Form/User/Administrator", "page_url": "http://site/app/user/Administrator",
			"ref_doctype": "User", "ref_docname": "Administrator", "context": '{"recent_errors": []}',
			# answered "A few questions": a GitLab issue may be made from it
			"validation": [{"q": "What should happen?", "a": "Line 2 shows the total"}]}
		args.update(kwargs)
		return frappe.get_doc("Issue", api.create_report(**args)["name"])

	# ---- schema

	def test_fields_sit_in_the_implementation_specific_section_at_the_top(self, _enqueue):
		meta = frappe.get_meta("Issue")
		first = meta.fields[0]
		self.assertEqual((first.fieldname, first.label), (setup.IMPLEMENTATION_SECTION, "Implementation Specific"))
		# the section and the team come from phamos/cockpits/setup.py, which setup.ensure_issue_fields
		# runs first; the section shows on every Issue and starts with the team (#1955); Phriend's fields follow
		# and carry the condition themselves; the Implementation shows on every Issue, after the team (#2112)
		self.assertFalse(first.depends_on)
		self.assertEqual(meta.fields[1].fieldname, setup.TEAM_FIELD)
		self.assertEqual(meta.fields[2].fieldname, "custom_implementation")
		self.assertFalse(meta.fields[2].depends_on)
		self.assertEqual(meta.fields[3].fieldname, "phriend_reported_by")
		self.assertEqual(meta.get_field("phriend_reported_by").depends_on, setup.PHRIEND_OR_GITLAB)
		self.assertEqual(meta.get_field("phriend_type").depends_on, setup.ONLY_PHRIEND)
		self.assertEqual(frappe.db.get_value("Custom Field", {"dt": "Issue", "fieldname": "phriend_type"}, "module"),
			"Phriend")

	def test_default_settings_are_set_once_and_kept_afterwards(self, _enqueue):
		frappe.db.set_single_value("Phriend Settings", "gitlab_project", "")
		setup.ensure_default_settings()
		self.assertEqual(frappe.db.get_single_value("Phriend Settings", "gitlab_project"), "phamos/phamos")
		frappe.db.set_single_value("Phriend Settings", "gitlab_project", "phamos/other")
		setup.ensure_default_settings()
		self.assertEqual(frappe.db.get_single_value("Phriend Settings", "gitlab_project"), "phamos/other")

	# ---- report -> Issue

	def test_report_becomes_an_issue_with_reporter_page_and_screenshot(self, _enqueue):
		issue = self.report(screenshot=PNG)
		self.assertEqual(issue.subject, "[Bug] Totals are wrong")
		self.assertEqual(issue.status, "Open")
		self.assertEqual(issue.priority, "High")  # Issue Priority has no Urgent
		self.assertEqual(issue.raised_by, frappe.db.get_value("User", "Administrator", "email") or "Administrator")
		self.assertEqual(issue.phriend_reported_by, "Administrator")
		self.assertEqual((issue.phriend_ref_doctype, issue.phriend_ref_docname), ("User", "Administrator"))
		self.assertIn("Line 2 shows 0", issue.description)
		self.assertTrue(issue.phriend_screenshot)
		file = frappe.get_doc("File", {"file_url": issue.phriend_screenshot})
		self.assertEqual((file.attached_to_doctype, file.attached_to_name, file.is_private), ("Issue", issue.name, 1))

	def test_report_is_assigned_to_the_reporter_or_the_configured_user(self, _enqueue):
		issue = self.report()
		self.assertTrue(frappe.db.exists("ToDo", {"reference_type": "Issue", "reference_name": issue.name,
			"allocated_to": "Administrator", "status": "Open"}))

		other = frappe.get_all("User", filters={"name": ["not in", ["Administrator", "Guest"]], "enabled": 1},
			pluck="name", limit=1)
		if not other:
			self.skipTest("needs a second enabled user")
		self.set_settings(assign_to=other[0])
		issue = self.report()
		self.assertTrue(frappe.db.exists("ToDo", {"reference_type": "Issue", "reference_name": issue.name,
			"allocated_to": other[0]}))

	def test_report_without_a_title_is_named_after_the_page(self, _enqueue):
		# every step of the flow can be skipped (#1899): no title, no comment, no screenshot
		issue = self.report(title="", comment="", page_title="User Administrator")
		self.assertEqual(issue.subject, "[Bug] User Administrator")

		issue = self.report(title="  ", page_title=None)
		self.assertEqual(issue.subject, "[Bug] User Administrator")  # from the record

		issue = self.report(title=None, page_title="", ref_doctype=None, ref_docname=None, route="Workspaces/Home")
		self.assertEqual(issue.subject, "[Bug] Workspaces/Home")

	def test_a_long_page_title_still_fits_the_subject(self, _enqueue):
		# a skipped title becomes the page name, which the client sends unchecked (review of !1160)
		issue = self.report(title="", page_title="Very long page " * 30)
		self.assertTrue(issue.subject.startswith("[Bug] Very long page"))
		self.assertLessEqual(len(issue.subject), 140)

	def test_jpeg_screenshot_is_saved_as_jpg(self, _enqueue):
		# the flow sends JPEG when it is smaller than PNG (#1899)
		buffer = io.BytesIO()
		Image.new("RGB", (4, 4), (17, 17, 17)).save(buffer, format="JPEG")
		jpeg = "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()

		issue = self.report(screenshot=jpeg)

		self.assertTrue(issue.phriend_screenshot.endswith(f"phriend-{issue.name}.jpg"))
		file_doc = frappe.get_doc("File", {"file_url": issue.phriend_screenshot})
		self.assertEqual(file_doc.get_content()[:3], b"\xff\xd8\xff")  # JPEG magic bytes
		self.assertTrue(file_doc.is_private)

	def test_a_broken_screenshot_costs_the_screenshot_not_the_report(self, _enqueue):
		# an empty canvas (page of 0 x 0 pixels) gives "data:,"; the report must still arrive (#1899)
		for broken in ("data:,", "data:image/png;base64,not-base64!", "data:image/gif;base64,R0lGODlh",
				"data:image/jpeg;base64," + base64.b64encode(b"<svg onload=alert(1)>").decode()):
			with self.subTest(broken=broken[:30]):
				issue = self.report(screenshot=broken)
				self.assertFalse(issue.phriend_screenshot)
				self.assertIn("The screenshot could not be saved", issue.description)
				self.assertFalse(frappe.get_all("File", {"attached_to_name": issue.name}))

	def test_added_images_are_attached_beside_the_screenshot(self, _enqueue):
		# besides the page screenshot, the flow sends the images the user added, each drawn on
		issue = self.report(screenshot=png((1, 2, 3)), images=[png((4, 5, 6)), png((7, 8, 9))])
		self.assertTrue(issue.phriend_screenshot)
		files = api._image_files(issue.name)
		# Frappe adds a hash to a name already taken on disk
		self.assertEqual([f.file_name[: len(issue.name) + 10] for f in files],
			[f"phriend-{issue.name}-1", f"phriend-{issue.name}-2"])
		self.assertNotIn(issue.phriend_screenshot, [f.file_url for f in files])
		for f in files:
			self.assertEqual((f.attached_to_doctype, f.attached_to_name, f.is_private), ("Issue", issue.name, 1))
			self.assertIn(f'src="{f.file_url}"', issue.description)

		# as JSON too (a form post), and without a page screenshot
		issue = self.report(images=json.dumps([PNG]))
		self.assertFalse(issue.phriend_screenshot)
		self.assertEqual(len(api._image_files(issue.name)), 1)

	def test_a_broken_or_extra_image_costs_that_image_not_the_report(self, _enqueue):
		issue = self.report(images=["data:,", PNG])
		self.assertEqual(len(api._image_files(issue.name)), 1)
		self.assertIn("An image could not be saved", issue.description)

		issue = self.report(images=[PNG] * (api.MAX_IMAGES + 2))
		self.assertEqual(len(api._image_files(issue.name)), api.MAX_IMAGES)
		self.assertIn(f"only {api.MAX_IMAGES} images are kept", issue.description)

		issue = self.report(images="not json")
		self.assertFalse(api._image_files(issue.name))

	def test_something_else_is_a_report_type(self, _enqueue):
		# the flow offers "Something else" next to Bug, Improvement and Question (#1900)
		issue = self.report(report_type="Other", title="Hard to say")
		self.assertEqual(issue.phriend_type, "Other")
		self.assertEqual(issue.subject, "[Other] Hard to say")
		options = frappe.get_meta("Issue").get_field("phriend_type").options.split("\n")
		self.assertIn("Other", options)

	def test_improvement_is_a_report_type_and_idea_is_not(self, _enqueue):
		# "Idea" read as "this creates a cockpit Idea"; the type is "Improvement" now (#1924)
		issue = self.report(report_type="Improvement", title="Could be faster")
		self.assertEqual(issue.phriend_type, "Improvement")
		self.assertEqual(issue.subject, "[Improvement] Could be faster")
		options = frappe.get_meta("Issue").get_field("phriend_type").options.split("\n")
		self.assertIn("Improvement", options)
		self.assertNotIn("Idea", options)
		# a tab still running the old flow sends "Idea": it arrives as an Improvement
		self.assertEqual(self.report(report_type="Idea").phriend_type, "Improvement")

	def test_patch_moves_idea_reports_to_improvement(self, _enqueue):
		from phamos.patches.v1_0 import rename_phriend_type_idea_to_improvement

		old = self.report(title="Old wish")
		frappe.db.set_value("Issue", old.name, {"phriend_type": "Idea", "subject": "[Idea] Old wish"})
		bug = self.report(title="Still a bug")

		rename_phriend_type_idea_to_improvement.execute()

		self.assertEqual(frappe.db.get_value("Issue", old.name, ["phriend_type", "subject"]),
			("Improvement", "[Idea] Old wish"))  # the subject stays as it was written
		self.assertEqual(frappe.db.get_value("Issue", bug.name, "phriend_type"), "Bug")

	def test_unknown_doctype_and_type_are_dropped(self, _enqueue):
		issue = self.report(ref_doctype="No Such DocType", report_type="Rant", priority="Whenever")
		self.assertFalse(issue.phriend_ref_doctype)
		self.assertFalse(issue.phriend_ref_docname)
		self.assertEqual(issue.phriend_type, "Bug")
		self.assertEqual(issue.priority, "Medium")

	def test_report_on_an_unsaved_form_keeps_the_doctype_and_route(self, _enqueue):
		issue = self.report(ref_doctype="Sales Order", ref_docname="new-sales-order-1",
			route="Form/Sales Order/new-sales-order-1")
		self.assertEqual(issue.phriend_ref_doctype, "Sales Order")
		self.assertFalse(issue.phriend_ref_docname)
		self.assertEqual(issue.phriend_route, "Form/Sales Order/new-sales-order-1")

	def test_report_is_refused_when_disabled_or_without_the_role(self, _enqueue):
		self.set_settings(enabled=0)
		with self.assertRaises(frappe.PermissionError):
			self.report()
		self.set_settings(enabled=1, allowed_role="No Such Role For Phriend")
		with self.assertRaises(frappe.PermissionError):
			self.report()

	def test_boot_shows_phriend_only_to_allowed_users(self, _enqueue):
		bootinfo = frappe._dict()
		boot_session(bootinfo)
		self.assertEqual(bootinfo.phriend["enabled"], 1)
		self.set_settings(allowed_role="No Such Role For Phriend")
		bootinfo = frappe._dict()
		boot_session(bootinfo)
		self.assertNotIn("phriend", bootinfo)

	def test_cockpits_boot_phriend_like_desk(self, _enqueue):
		# the cockpits load no Desk boot: get_spa_boot carries the flag and the versions (#1900)
		boot = get_spa_boot("/personal-cockpit")
		self.assertEqual(boot.phriend["enabled"], 1)
		self.assertTrue(boot.versions.get("phamos"))
		self.set_settings(enabled=0)
		boot = get_spa_boot("/personal-cockpit")
		self.assertIsNone(boot.phriend)
		self.assertEqual(boot.versions, {})  # only Phriend needs them

	def test_website_boots_phriend_for_desk_users_only(self, _enqueue):
		# the website has no Desk boot: get_web_boot carries the flag and the versions (#2104)
		boot = api.get_web_boot()
		self.assertEqual(boot["enabled"], 1)
		self.assertTrue(boot["versions"].get("phamos"))
		# Phriend's words in the user's language, as the cockpits have them
		frappe.local.lang = "de"
		try:
			self.assertEqual(api.get_web_boot()["messages_key"], f"de:{boot['versions']['phamos']}")
			self.assertEqual(api.get_web_translations().get("Something else"), "Etwas anderes")
		finally:
			frappe.local.lang = "en"
		self.assertEqual(api.get_web_boot()["messages_key"], "")
		# the Allowed role and the switch count as in Desk
		self.set_settings(allowed_role="No Such Role For Phriend")
		self.assertIsNone(api.get_web_boot())
		self.set_settings(allowed_role=None, enabled=0)
		self.assertIsNone(api.get_web_boot())
		# a portal login never gets it, even with no Allowed role (PM, 2026-11-23)
		self.set_settings(enabled=1)
		portal = frappe.get_doc(
			{"doctype": "User", "email": "phriend-portal@example.com", "first_name": "Portal", "send_welcome_email": 0}
		).insert(ignore_permissions=True)
		self.assertEqual(portal.user_type, "Website User")
		frappe.set_user(portal.name)
		self.assertIsNone(api.get_web_boot())
		self.assertEqual(api.get_web_translations(), {})
		frappe.set_user("Guest")
		self.assertIsNone(api.get_web_boot())

	def test_badge_counts_open_reports_by_record_doctype_or_page(self, _enqueue):
		on_record = self.report()  # about User Administrator
		self.report(ref_docname="Guest")  # another User
		on_page = self.report(ref_doctype=None, ref_docname=None, route="sales-cockpit/leads/follow-ups")
		closed = self.report()
		closed.db_set("status", "Closed")

		self.assertEqual(api.count_open_reports(ref_doctype="User", ref_docname="Administrator"), 1)
		self.assertEqual(api.count_open_reports(ref_doctype="User"), 2)
		self.assertEqual(api.count_open_reports(route="sales-cockpit/leads/follow-ups"), 1)
		self.assertEqual(api.count_open_reports(), 0)
		self.assertTrue(on_record.name and on_page.name)

		# not for this user: 0, and no message left in the response for the cockpit to show
		frappe.clear_messages()
		self.set_settings(allowed_role="No Such Role For Phriend")
		self.assertEqual(api.count_open_reports(ref_doctype="User"), 0)
		self.assertFalse(frappe.local.message_log)

		# a filter operator smuggled in as an argument is taken as plain text
		self.set_settings(allowed_role="System Manager")
		self.assertEqual(api.count_open_reports(ref_doctype=["like", "%"]), 0)

	def test_first_step_lists_the_open_reports_about_this_page(self, _enqueue):
		# "Already reported here?" on the first step (PM, 2026-11-15)
		older = self.report(title="Older one")
		newer = self.report(title="Newer one", report_type="Improvement")
		closed = self.report(title="Done already")
		closed.db_set("status", "Closed")
		self.report(title="About another user", ref_docname="Guest")
		frappe.db.set_value("Issue", older.name, "creation", "2026-01-01 10:00:00")

		result = api.get_open_reports(ref_doctype="User", ref_docname="Administrator")

		self.assertEqual(result["count"], 2)
		self.assertEqual([r["name"] for r in result["reports"]], [newer.name, older.name])  # newest first
		first = result["reports"][0]
		self.assertEqual(first["title"], "Newer one")  # without "[Improvement] "
		self.assertEqual(first["type"], "Improvement")
		self.assertTrue(first["when"])

		for i in range(5):
			self.report(title=f"Many {i}")
		many = api.get_open_reports(ref_doctype="User", ref_docname="Administrator")
		self.assertEqual((many["count"], len(many["reports"])), (7, 5))  # all counted, five listed

		nothing = {"count": 0, "capped": False, "reports": []}
		self.assertEqual(api.get_open_reports(), nothing)
		self.set_settings(allowed_role="No Such Role For Phriend")
		self.assertEqual(api.get_open_reports(ref_doctype="User"), nothing)

	def test_open_reports_only_for_records_and_issues_the_user_may_read(self, _enqueue):
		# a report's title says something about its record: don't answer for records one can't read
		self.report(title="About the Administrator user")
		self.set_settings(allowed_role="")
		guest_like = "phriend-no-read@example.com"
		if not frappe.db.exists("User", guest_like):
			frappe.get_doc({"doctype": "User", "email": guest_like, "first_name": "No Read",
				"send_welcome_email": 0}).insert(ignore_permissions=True)
		frappe.set_user(guest_like)
		frappe.clear_messages()
		self.assertEqual(api.get_open_reports(ref_doctype="User", ref_docname="Administrator")["count"], 0)
		self.assertEqual(api.count_open_reports(ref_doctype="User", ref_docname="Administrator"), 0)
		self.assertEqual(api.get_open_reports(ref_doctype="No Such DocType")["count"], 0)
		self.assertFalse(frappe.local.message_log)

	# ---- keyboard shortcut (#1900)

	def test_shortcuts_are_written_one_way_and_risky_ones_are_refused(self, _enqueue):
		self.assertEqual(shortcut.normalize("cmd+p"), "Mod+P")
		self.assertEqual(shortcut.normalize(" shift + command + k "), "Mod+Shift+K")
		self.assertEqual(shortcut.normalize("Ctrl+F5"), "Ctrl+F5")
		self.assertEqual(shortcut.normalize(""), "")
		# the examples the browser side's test (shortcut.test.js) checks too: both sides agree
		with open(frappe.get_app_path("phamos", "public", "js", "phriend", "shortcut_rules.json")) as f:
			examples = json.load(f)["examples"]
		for good in examples["allowed"]:
			with self.subTest(allowed=good):
				self.assertEqual(shortcut.normalize(good), good)
		for bad in examples["refused"] + ["Hyper+P", "Option+L"]:
			with self.subTest(refused=bad), self.assertRaises(frappe.ValidationError):
				shortcut.normalize(bad)

	def test_each_user_can_change_switch_off_or_reset_their_shortcut(self, _enqueue):
		self.addCleanup(frappe.defaults.clear_user_default, shortcut.USER_DEFAULT)
		self.set_settings(shortcut="Mod+P")
		self.assertEqual(phriend_boot()["shortcut"], "Mod+P")

		self.assertEqual(api.set_my_shortcut("cmd+shift+k"), "Mod+Shift+K")
		# Administrator may open the Implementation Cockpit, so the report flow links to it (#1671)
		self.assertEqual(
			phriend_boot(),
			{"enabled": 1, "shortcut": "Mod+Shift+K", "default_shortcut": "Mod+P", "has_target": 0, "implementation_cockpit": 1,
				"features": {"reactions": 1, "quiet_mode": 0, "one_voice": 0, "events": 0, "easter_eggs": 0,
				"rate_fixes": 0, "clarifying_questions": 1}, "quiet": None, "can_configure": 1,
				"voice": None},
		)

		self.assertEqual(api.set_my_shortcut("Off"), "")
		self.assertEqual(phriend_boot()["shortcut"], "")

		self.assertEqual(api.set_my_shortcut(""), "Mod+P")  # back to the site's
		with self.assertRaises(frappe.ValidationError):
			api.set_my_shortcut("p")
		self.assertEqual(phriend_boot()["shortcut"], "Mod+P")

		# not for users Phriend isn't for
		self.set_settings(allowed_role="No Such Role For Phriend")
		with self.assertRaises(frappe.PermissionError):
			api.set_my_shortcut("Mod+K")

	def test_existing_sites_get_mod_p_once_and_an_empty_shortcut_stays_off(self, _enqueue):
		self.addCleanup(self.set_settings, shortcut="Mod+P")
		frappe.db.delete("Singles", {"doctype": "Phriend Settings", "field": "shortcut"})
		setup.ensure_default_shortcut()
		self.assertEqual(frappe.db.get_single_value("Phriend Settings", "shortcut"), "Mod+P")
		frappe.db.set_single_value("Phriend Settings", "shortcut", "")
		setup.ensure_default_shortcut()
		self.assertEqual(frappe.db.get_single_value("Phriend Settings", "shortcut") or "", "")

	def test_hands_and_reactions_start_on_and_can_be_switched_off(self, _enqueue):
		# a site that saved Phriend Settings before the switch existed gets it on once (#2009)
		self.addCleanup(self.set_settings, reactions=1)
		frappe.db.delete("Singles", {"doctype": "Phriend Settings", "field": "reactions"})
		setup.ensure_default_features()
		frappe.clear_document_cache("Phriend Settings", "Phriend Settings")
		self.assertEqual(phriend_boot()["features"]["reactions"], 1)

		# switched off in the form: Desk and the cockpits get 0, and a migrate keeps it off
		self.set_settings(reactions=0)
		setup.ensure_default_features()
		frappe.clear_document_cache("Phriend Settings", "Phriend Settings")
		self.assertEqual(phriend_boot()["features"]["reactions"], 0)

	def test_leave_me_in_peace_needs_its_switch_and_keeps_to_its_limits(self, _enqueue):
		# #2010: each user's quiet time and warning mute, as user defaults
		for key in (phriend_quiet.QUIET_DEFAULT, phriend_quiet.MUTE_DEFAULT):
			self.addCleanup(frappe.defaults.clear_user_default, key)
		with self.assertRaises(frappe.PermissionError):
			api.set_my_quiet("forever")  # off by default
		self.assertIsNone(phriend_boot()["quiet"])

		self.set_settings(quiet_mode=1)
		now = phriend_quiet.now_ms()
		hour = now + 60 * 60 * 1000
		self.assertEqual(api.set_my_quiet(str(hour))["quiet_until"], hour)
		self.assertEqual(phriend_boot()["quiet"]["quiet_until"], hour)
		self.assertEqual(api.set_my_quiet("forever")["quiet_until"], "forever")
		# "for 1 hour" is counted on the server's clock, and the state carries that clock
		state = api.set_my_quiet(minutes=60)
		self.assertAlmostEqual(state["quiet_until"], state["server_now"] + 60 * 60 * 1000, delta=1000)
		for refused in (now - 1000, now + 26 * 60 * 60 * 1000, "soon"):
			with self.subTest(until=refused), self.assertRaises(frappe.ValidationError):
				api.set_my_quiet(refused)
		self.assertIsNone(api.set_my_quiet("")["quiet_until"])  # back

		# a malformed or non-positive number of minutes is refused, not taken as "come back"
		for refused in ("abc", "0", "-5"):
			with self.subTest(minutes=refused), self.assertRaises(frappe.ValidationError):
				api.set_my_quiet(minutes=refused)

		# a migrate doesn't switch the new feature on (only the ones that start on)
		frappe.db.delete("Singles", {"doctype": "Phriend Settings", "field": "quiet_mode"})
		setup.ensure_default_features()
		self.assertFalse(frappe.db.get_single_value("Phriend Settings", "quiet_mode"))
		self.set_settings(quiet_mode=1)

		muted = api.set_my_warning_mute(90)["warnings_muted_until"]
		self.assertAlmostEqual(muted, now + 90 * 60 * 1000, delta=60 * 1000)
		with self.assertRaises(frappe.ValidationError):
			api.set_my_warning_mute(120)  # 90 minutes at most
		self.assertIsNone(api.set_my_warning_mute(0)["warnings_muted_until"])

		# a time that has passed reads as not quiet
		frappe.defaults.set_user_default(phriend_quiet.QUIET_DEFAULT, str(now - 1))
		self.assertIsNone(phriend_quiet.state()["quiet_until"])

	def test_one_voice_counts_each_users_bubbles_per_day(self, _enqueue):
		# #2011: at most "Bubbles per Day" unprompted bubbles per user and (the browser's) day
		frappe.defaults.clear_user_default(phriend_voice.DAY_DEFAULT)  # a count from using the dev site
		self.addCleanup(frappe.defaults.clear_user_default, phriend_voice.DAY_DEFAULT)
		with self.assertRaises(frappe.PermissionError):
			api.claim_my_bubble("2026-11-21")  # off by default
		self.assertIsNone(phriend_boot()["voice"])

		self.set_settings(one_voice=1, bubbles_per_day=2)
		self.assertEqual(phriend_boot()["voice"], {"day": "", "used": 0, "limit": 2})
		self.assertEqual(api.claim_my_bubble("2026-11-21")["granted"], 1)
		self.assertEqual(api.claim_my_bubble("2026-11-21")["granted"], 1)
		third = api.claim_my_bubble("2026-11-21")
		self.assertEqual((third["granted"], third["used"]), (0, 2))
		self.assertEqual(phriend_boot()["voice"], {"day": "2026-11-21", "used": 2, "limit": 2})
		self.assertEqual(api.claim_my_bubble("2026-11-22")["granted"], 1)  # a new day
		with self.assertRaises(frappe.ValidationError):
			api.claim_my_bubble("tomorrow")

		self.set_settings(bubbles_per_day=0)  # never by itself
		self.assertEqual(api.claim_my_bubble("2026-11-23")["granted"], 0)

		# sites that saved Phriend Settings before the field existed get 1, once
		frappe.db.delete("Singles", {"doctype": "Phriend Settings", "field": ["in", ["bubbles_per_day", "one_voice"]]})
		setup.ensure_default_features()
		def stored(field):
			rows = frappe.db.sql("select value from `tabSingles` where doctype='Phriend Settings' and field=%s", field)
			return rows[0][0] if rows else None

		self.assertEqual(int(stored("bubbles_per_day")), 1)
		self.assertFalse(int(stored("one_voice") or 0))

	@patch("frappe.publish_realtime")
	def test_events_reach_one_users_phriend_only_while_switched_on(self, publish, _enqueue):
		# #2012: off by default, nothing is sent
		self.assertFalse(phriend_events.send("Administrator", "idea_vote", "x"))
		publish.assert_not_called()

		self.set_settings(events=1)
		self.assertTrue(phriend_events.send("Administrator", "idea_vote", "Someone voted"))
		event, payload = publish.call_args.args
		self.assertEqual(event, "phriend_event")
		self.assertEqual(publish.call_args.kwargs["user"], "Administrator")
		self.assertEqual((payload["kind"], payload["level"], payload["gesture"]), ("idea_vote", "reaction", "heart"))

		# failures are red warnings while ticked, notes otherwise; sent at once (a rollback follows)
		phriend_events.send("Administrator", "ai_run_failed", "x", "/app/issue/ISS-1")
		self.assertEqual(publish.call_args.args[1]["level"], "warning")
		self.assertFalse(publish.call_args.kwargs["after_commit"])
		self.set_settings(warn_ai_run_failed=0)
		phriend_events.send("Administrator", "ai_run_failed", "x")
		self.assertEqual(publish.call_args.args[1]["level"], "note")

		# a link only to this site or https; never to Guest, unknown kinds or users without the role
		for bad in ("javascript:alert(1)", "//evil.example/x", "/\\evil.example", "http://plain.example"):
			phriend_events.send("Administrator", "gitlab_issue", "x", bad)
			self.assertEqual(publish.call_args.args[1]["link"], "", bad)
		phriend_events.send("Administrator", "gitlab_issue", "x", "/app/issue/ISS 1")
		self.assertEqual(publish.call_args.args[1]["link"], "/app/issue/ISS 1")
		publish.reset_mock()
		self.assertFalse(phriend_events.send("Guest", "idea_vote"))
		self.assertFalse(phriend_events.send("Administrator", "no_such_kind"))
		self.set_settings(allowed_role="No Such Role For Phriend")
		self.assertFalse(phriend_events.send("Administrator", "idea_vote"))
		publish.assert_not_called()

	@patch("frappe.publish_realtime")
	def test_system_warnings_go_to_the_warning_role_and_the_sync_still_fails(self, publish, _enqueue):
		from phamos.gitlab_integration import gitlab_utils

		self.set_settings(events=1, warning_role="System Manager")
		self.assertIn("Administrator", phriend_events.warning_receivers())
		with patch.object(gitlab_utils, "sync_projects_only", side_effect=RuntimeError("GitLab down")):
			with self.assertRaises(RuntimeError):
				gitlab_utils.sync_gitlab_data()
		users = {c.kwargs["user"] for c in publish.call_args_list if c.args[0] == "phriend_event"}
		self.assertIn("Administrator", users)
		self.assertTrue(all(c.args[1]["kind"] == "gitlab_sync_failed" for c in publish.call_args_list))

	@patch("frappe.publish_realtime")
	def test_a_failed_ai_run_links_to_its_record_with_the_name_encoded(self, publish, _enqueue):
		# AI review of !1279: a name with a space or "/" must not break the link
		self.set_settings(events=1)
		run = frappe._dict(triggered_by="Administrator", reference_doctype="Accounting Receipt", reference_name="AR 1/2")
		phriend_events.ai_run_failed(run)
		self.assertEqual(publish.call_args.args[1]["link"], "/app/accounting-receipt/AR%201%2F2")

	@patch("frappe.publish_realtime")
	def test_quiet_changes_reach_the_users_other_tabs(self, publish, _enqueue):
		self.addCleanup(frappe.defaults.clear_user_default, phriend_quiet.QUIET_DEFAULT)
		self.set_settings(quiet_mode=1)
		api.set_my_quiet("forever")
		event, payload = publish.call_args.args
		self.assertEqual((event, payload["kind"], payload["state"]["quiet_until"]), ("phriend_event", "quiet", "forever"))
		self.assertEqual(publish.call_args.kwargs["user"], "Administrator")

	@patch("frappe.publish_realtime")
	def test_a_test_event_needs_the_switch_and_settings_rights(self, publish, _enqueue):
		with self.assertRaises(frappe.PermissionError):
			api.send_test_event("idea_vote")
		self.set_settings(events=1)
		self.assertTrue(api.send_test_event("gitlab_issue"))
		with self.assertRaises(frappe.ValidationError):
			api.send_test_event("nonsense")

	# ---- rating a fix (#2014)

	def live_report(self, report_type="Bug", days_ago=2, **dates):
		"""A Phriend report of Administrator with one GitLab issue on production since `days_ago`."""
		report = self.report(report_type=report_type)
		frappe.db.set_value("Issue", report.name, "phriend_reported_by", "Administrator")
		when = dates.get("when") or frappe.utils.add_days(frappe.utils.now_datetime(), -days_ago)
		frappe.get_doc({"doctype": "GitLab Issue", "issue": report.name, "testing_on_production_at": when}).insert(
			ignore_permissions=True)
		return report

	@patch("frappe.publish_realtime")
	def test_a_live_report_is_rated_twice_by_its_reporter(self, publish, _enqueue):
		self.assertEqual(phriend_feedback.create_due_requests(), [])  # off by default
		self.set_settings(rate_fixes=1, battle_tested_weeks=6)
		bug = self.live_report("Bug", days_ago=2)
		improvement = self.live_report("Improvement", days_ago=6 * 7 + 3)
		question = self.live_report("Question", days_ago=1)
		created = phriend_feedback.create_due_requests()
		rows = {r.subject_name: r for r in frappe.get_all(phriend_feedback.DOCTYPE, filters={"name": ["in", created]},
			fields=["subject_name", "round", "kind", "user", "status"])}
		self.assertEqual((rows[bug.name].round, rows[bug.name].kind), ("First impression", "Thumbs"))
		self.assertEqual((rows[improvement.name].round, rows[improvement.name].kind), ("Battle tested", "Stars"))
		self.assertNotIn(question.name, rows)  # questions aren't rated
		self.assertTrue(all(r.user == "Administrator" and r.status == "Open" for r in rows.values()))
		# the reporter's Phriend hears it at once, and nothing is asked twice
		self.assertTrue(any(c.args[1].get("kind") == "rate_fix" for c in publish.call_args_list))
		self.assertEqual(phriend_feedback.create_due_requests(), [])
		# the user's open questions come fresh from the API (Desk caches the boot)
		self.assertLessEqual(set(created), {r["name"] for r in api.get_my_feedback_requests()})

	def test_not_live_until_every_gitlab_issue_is_on_production(self, _enqueue):
		self.set_settings(rate_fixes=1)
		report = self.live_report("Bug", days_ago=1)
		self.assertIsNotNone(phriend_feedback.live_since(report.name))
		frappe.get_doc({"doctype": "GitLab Issue", "issue": report.name}).insert(ignore_permissions=True)
		self.assertIsNone(phriend_feedback.live_since(report.name))
		now = frappe.utils.now_datetime()
		self.assertEqual(phriend_feedback.due_round(frappe.utils.add_days(now, -13), now), "First impression")
		self.assertIsNone(phriend_feedback.due_round(frappe.utils.add_days(now, -14), now))
		self.assertEqual(phriend_feedback.due_round(frappe.utils.add_days(now, -42), now), "Battle tested")
		self.assertIsNone(phriend_feedback.due_round(frappe.utils.add_days(now, -56), now))

	@patch("frappe.publish_realtime")
	def test_answers_are_checked_and_closing_puts_it_off_three_times(self, publish, _enqueue):
		self.set_settings(rate_fixes=1)
		bug = self.live_report("Bug", days_ago=1)
		name = api.ask_feedback_now(bug.name, "First impression")
		with self.assertRaises(frappe.ValidationError):
			api.answer_feedback(name, 4)  # thumbs only
		self.set_settings(anonymous_feedback=1)
		api.answer_feedback(name, -1, "  still wrong on page 2 ")
		doc = frappe.get_doc(phriend_feedback.DOCTYPE, name)
		self.assertEqual((doc.status, doc.rating, doc.comment, doc.anonymous), ("Answered", -1, "still wrong on page 2", 1))
		with self.assertRaises(frappe.ValidationError):
			api.answer_feedback(name, 1)  # once

		later = api.ask_feedback_now(bug.name, "Battle tested")
		for _ in range(2):
			self.assertEqual(api.defer_feedback(later)["status"], "Open")
		self.assertEqual(api.defer_feedback(later)["status"], "Declined")  # the third time it rests

		improvement = self.live_report("Improvement", days_ago=1)
		third = api.ask_feedback_now(improvement.name, "First impression")
		self.assertEqual(api.decline_feedback(third)["status"], "Declined")

	@patch("frappe.publish_realtime")
	def test_only_the_asked_person_may_answer(self, publish, _enqueue):
		self.set_settings(rate_fixes=1)
		name = api.ask_feedback_now(self.live_report("Bug").name, "First impression")
		other = "phriend-other@example.com"
		if not frappe.db.exists("User", other):
			frappe.get_doc({"doctype": "User", "email": other, "first_name": "Other", "send_welcome_email": 0,
				"roles": [{"role": "System Manager"}]}).insert(ignore_permissions=True)
		frappe.set_user(other)
		with self.assertRaises(frappe.PermissionError):
			api.answer_feedback(name, 1)
		frappe.set_user("Administrator")
		self.set_settings(rate_fixes=0)
		with self.assertRaises(frappe.PermissionError):
			api.answer_feedback(name, 1)  # switched off

	def test_settings_save_the_shortcut_in_one_spelling(self, _enqueue):
		doc = frappe.get_doc("Phriend Settings")
		doc.shortcut = "command+shift+k"
		doc.save()
		self.assertEqual(doc.shortcut, "Mod+Shift+K")

	# ---- Issue -> GitLab

	def implementation(self, name=GITLAB_IMPLEMENTATION):
		if not frappe.db.exists("Implementation", name):
			frappe.get_doc({"doctype": "Implementation", "name": name, "customer": "_Test Customer", "status": "Open"}).db_insert()
		return name

	def gitlab_project(self, project_id="4242", namespace="phamos/phamos", implementation=GITLAB_IMPLEMENTATION):
		"""A GitLab Project of `implementation`, which reports made from now on belong to (#2167)."""
		self.set_settings(system_implementation=self.implementation(implementation))
		if not frappe.db.exists("GitLab Project", project_id):
			frappe.get_doc({"doctype": "GitLab Project", "project_id": project_id, "namespace": namespace,
				"web_url": f"https://git.example.com/{namespace}", "title": "phamos"}).insert(ignore_permissions=True)
		frappe.db.set_value("GitLab Project", project_id, "implementation", implementation)
		return project_id

	def created(self, iid, project_id="4242", **extra):
		"""GitLab's answer to POST /projects/:id/issues."""
		return {"web_url": f"https://git.example.com/phamos/phamos/-/issues/{iid}", "iid": iid, "project_id": int(project_id),
			"references": {"full": f"phamos/phamos#{iid}"}, "title": f"Issue {iid}", "state": "opened",
			"labels": ["phriend", "bug"], "created_at": "2026-11-17T09:30:00.000Z",
			"assignees": [{"name": "Dev One", "username": "dev1"}], **extra}

	@patch("phamos.phriend.api.requests.post")
	def test_gitlab_issue_goes_to_its_implementations_project_and_is_linked(self, post, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project()
		issue = self.report(screenshot=PNG)
		post.side_effect = [
			response(json={"markdown": "![shot](/uploads/x/shot.png)"}),
			response(json=self.created(7)),
		]

		result = api.create_gitlab_issue(issue.name, labels="phriend,bug")

		self.assertEqual(result["iid"], 7)
		upload, create = post.call_args_list
		self.assertEqual(upload.args[0], "https://git.example.com/api/v4/projects/4242/uploads")
		self.assertEqual(create.args[0], "https://git.example.com/api/v4/projects/4242/issues")
		self.assertEqual(create.kwargs["headers"], {"PRIVATE-TOKEN": "glpat-test"})
		payload = create.kwargs["data"]
		self.assertEqual(payload["labels"], "phriend,bug")
		self.assertIn("![shot](/uploads/x/shot.png)", payload["description"])
		self.assertIn("- Reported by:", payload["description"])
		self.assertIn("## Validation\n\n- [ ] What should happen? → Line 2 shows the total\n", payload["description"])
		self.assertIn("**User** `Administrator`", payload["description"])
		self.assertEqual(frappe.db.get_value("Issue", issue.name, "gitlab_issue_url"),
			"https://git.example.com/phamos/phamos/-/issues/7")

		# the GitLab Issue record exists at once, linked to the Issue
		self.assertEqual(result["gitlab_issue"], "4242-7")
		record = frappe.get_doc("GitLab Issue", "4242-7")
		self.assertEqual((record.issue, record.issue_id, record.gitlab_project, record.state),
			(issue.name, "7", "4242", "opened"))
		self.assertEqual((record.labels, record.assignee, record.gitlab_username), ("phriend, bug", "Dev One", "dev1"))
		self.assertEqual(str(record.created_at), "2026-11-17 09:30:00")

	@patch("phamos.phriend.api.requests.post")
	def test_gitlab_issue_carries_the_added_images(self, post, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project()
		issue = self.report(screenshot=png((11, 2, 3)), images=[png((14, 5, 6)), png((17, 8, 9))])
		post.side_effect = [
			response(json={"markdown": "![shot](/uploads/x/shot.png)"}),
			response(json={"markdown": "![one](/uploads/x/one.png)"}),
			response(json={"markdown": "![two](/uploads/x/two.png)"}),
			response(json=self.created(8)),
		]

		api.create_gitlab_issue(issue.name)

		*uploads, create = post.call_args_list
		self.assertEqual([u.kwargs["files"]["file"][0][: len(issue.name) + 10] for u in uploads[1:]],
			[f"phriend-{issue.name}-1", f"phriend-{issue.name}-2"])
		description = create.kwargs["data"]["description"]
		self.assertIn("## Images", description)
		self.assertLess(description.index("shot.png"), description.index("one.png"))
		self.assertLess(description.index("one.png"), description.index("two.png"))

	@patch("phamos.phriend.api.requests.post")
	def test_an_issue_can_hold_several_gitlab_issues(self, post, _enqueue):
		from phamos.phriend.gitlab_issues import issue_gitlab_issues

		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project()
		issue = self.report()
		post.side_effect = [response(json=self.created(7)), response(json=self.created(8, state="closed"))]

		api.create_gitlab_issue(issue.name)
		api.create_gitlab_issue(issue.name, title="The second part")

		self.assertEqual(post.call_args.kwargs["data"]["title"], "The second part")
		# the field keeps the first; the records hold all of them
		self.assertTrue(frappe.db.get_value("Issue", issue.name, "gitlab_issue_url").endswith("/issues/7"))
		rows = issue_gitlab_issues(issue.name)
		self.assertEqual([row["reference"] for row in rows], ["phamos/phamos#7", "phamos/phamos#8"])
		self.assertEqual(rows[1]["state"], "closed")
		self.assertEqual(rows[0]["labels"], ["phriend", "bug"])
		self.assertEqual(rows[0]["url"], "https://git.example.com/phamos/phamos/-/issues/7")

	@patch("phamos.phriend.api.requests.post")
	def test_a_record_the_webhook_created_first_gets_the_link(self, post, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project()
		frappe.get_doc({"doctype": "GitLab Issue", "issue_id": "9", "gitlab_project": "4242", "title": "From the webhook",
			"state": "opened"}).insert(ignore_permissions=True)
		issue = self.report()
		post.return_value = response(json=self.created(9))

		result = api.create_gitlab_issue(issue.name)

		self.assertEqual(result["gitlab_issue"], "4242-9")
		self.assertEqual(frappe.db.count("GitLab Issue", {"gitlab_project": "4242", "issue_id": "9"}), 1)
		self.assertEqual(frappe.db.get_value("GitLab Issue", "4242-9", ["issue", "title"]), (issue.name, "From the webhook"))

	@patch("phamos.phriend.api.requests.post")
	def test_unknown_gitlab_project_keeps_the_url_and_logs(self, post, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project()
		issue = self.report()
		post.return_value = response(json=self.created(5, project_id="999999"))
		logs = frappe.db.count("Error Log", {"method": "Phriend: GitLab project not synced"})

		result = api.create_gitlab_issue(issue.name)

		self.assertIsNone(result["gitlab_issue"])
		self.assertTrue(frappe.db.get_value("Issue", issue.name, "gitlab_issue_url").endswith("/issues/5"))
		self.assertFalse(frappe.db.exists("GitLab Issue", {"issue": issue.name}))
		self.assertEqual(frappe.db.count("Error Log", {"method": "Phriend: GitLab project not synced"}), logs + 1)

	@patch("phamos.phriend.api.link_created", side_effect=frappe.ValidationError("broken record"))
	@patch("phamos.phriend.api.requests.post")
	def test_a_failed_link_keeps_the_gitlab_issue_so_no_retry_makes_a_second(self, post, _link, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project()
		issue = self.report()
		post.return_value = response(json=self.created(12))
		logs = frappe.db.count("Error Log", {"method": "Phriend: linking the GitLab issue failed"})

		result = api.create_gitlab_issue(issue.name)

		self.assertIsNone(result["gitlab_issue"])
		self.assertTrue(frappe.db.get_value("Issue", issue.name, "gitlab_issue_url").endswith("/issues/12"))
		self.assertTrue(frappe.db.exists("Comment", {"reference_name": issue.name, "content": ["like", "%GitLab issue created%"]}))
		self.assertEqual(frappe.db.count("Error Log", {"method": "Phriend: linking the GitLab issue failed"}), logs + 1)

	@patch("phamos.phriend.api.requests.post")
	def test_issue_not_from_phriend_sends_its_description(self, post, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project()
		issue = frappe.get_doc({"doctype": "Issue", "subject": "Plain issue", "custom_implementation": GITLAB_IMPLEMENTATION,
			"description": "<p>Totals are <b>wrong</b></p>"}).insert(ignore_permissions=True)
		post.return_value = response(json=self.created(11))

		api.create_gitlab_issue(issue.name)

		self.assertEqual(len(post.call_args_list), 1)  # no screenshot upload
		description = post.call_args.kwargs["data"]["description"]
		self.assertIn("Totals are **wrong**", description)
		self.assertNotIn("Reported via Phriend", description)
		self.assertIn(f"From ERPNext Issue [{issue.name}]", description)
		self.assertEqual(frappe.db.get_value("GitLab Issue", "4242-11", "issue"), issue.name)

	# ---- the GitLab project comes from the Issue's Implementation; none found: no GitLab issue (#2167)

	@patch("phamos.phriend.api.requests.post")
	def test_gitlab_issue_ignores_the_settings_project(self, post, _enqueue):
		self.set_settings(gitlab_token="glpat-test", gitlab_project="phamos/phamos")
		self.gitlab_project("5151", namespace="customer/erp")
		issue = self.report()
		post.return_value = response(json=self.created(3, project_id="5151"))

		result = api.create_gitlab_issue(issue.name)

		self.assertEqual(post.call_args.args[0], "https://git.example.com/api/v4/projects/5151/issues")
		self.assertEqual(result["gitlab_issue"], "5151-3")

	@patch("phamos.phriend.api.requests.post")
	def test_no_gitlab_issue_without_an_implementation(self, post, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project()
		issue = self.report()
		issue.db_set("custom_implementation", None)

		with self.assertRaises(frappe.ValidationError) as raised:
			api.create_gitlab_issue(issue.name)

		self.assertIn("Implementation", str(raised.exception))
		post.assert_not_called()
		self.assertFalse(api.get_gitlab_defaults(issue.name)["implementation"])

	@patch("phamos.phriend.api.requests.post")
	def test_no_gitlab_issue_when_the_implementation_has_no_gitlab_project(self, post, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project()
		issue = self.report()
		issue.db_set("custom_implementation", self.implementation("PHRIEND-TEST-2167-B"))

		with self.assertRaises(frappe.ValidationError) as raised:
			api.create_gitlab_issue(issue.name)

		self.assertIn("No GitLab Project is linked to Implementation PHRIEND-TEST-2167-B", str(raised.exception))
		post.assert_not_called()
		self.assertEqual(api.get_gitlab_defaults(issue.name)["gitlab_projects"], [])

	@patch("phamos.phriend.api.requests.post")
	def test_a_project_of_another_implementation_is_refused(self, post, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project("6161", namespace="other/erp", implementation="PHRIEND-TEST-2167-B")
		self.gitlab_project()
		issue = self.report()

		with self.assertRaises(frappe.ValidationError):
			api.create_gitlab_issue(issue.name, gitlab_project="6161")

		post.assert_not_called()

	@patch("phamos.phriend.api.requests.post")
	def test_several_projects_need_a_choice(self, post, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project("7171", namespace="customer/web")
		self.gitlab_project()
		issue = self.report()

		defaults = api.get_gitlab_defaults(issue.name)
		self.assertEqual(defaults["implementation"], GITLAB_IMPLEMENTATION)
		self.assertEqual(defaults["gitlab_projects"],
			[{"name": "7171", "label": "customer/web"}, {"name": "4242", "label": "phamos/phamos"}])
		with self.assertRaises(frappe.ValidationError):
			api.create_gitlab_issue(issue.name)
		post.assert_not_called()

		post.return_value = response(json=self.created(4, project_id="7171"))
		api.create_gitlab_issue(issue.name, gitlab_project="7171")
		self.assertEqual(post.call_args.args[0], "https://git.example.com/api/v4/projects/7171/issues")

	@patch("phamos.phriend.api.requests.post")
	def test_labels_use_the_projects_spelling_and_are_never_created(self, post, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project()
		issue = self.report()
		post.return_value = response(json=self.created(5))

		api.create_gitlab_issue(issue.name, labels=" ready  for dev , PHRIEND,phriend")
		self.assertEqual(post.call_args.kwargs["data"]["labels"], "Ready for Dev,phriend")

		post.reset_mock()
		with self.assertRaises(frappe.ValidationError) as raised:
			api.create_gitlab_issue(issue.name, labels="Ready for Dev,ready dev")
		self.assertIn("ready dev", str(raised.exception))
		post.assert_not_called()  # an unknown label would have been created in GitLab

	def milestone(self, milestone_id, gitlab_project="4242", state="active"):
		doc = frappe.get_doc({"doctype": "GitLab Milestones", "milestone_id": milestone_id, "title": f"Milestone {milestone_id}",
			"gitlab_project": gitlab_project}).insert(ignore_permissions=True)
		doc.db_set("state", state)
		return doc

	@patch("phamos.phriend.api.requests.post")
	def test_a_milestone_can_be_set(self, post, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project()
		self.milestone(990031)
		self.milestone(990032, state="closed")
		issue = self.report()
		post.return_value = response(json=self.created(6))

		api.create_gitlab_issue(issue.name, milestone="990031")
		self.assertEqual(post.call_args.kwargs["data"]["milestone_id"], 990031)

		api.create_gitlab_issue(issue.name, milestone="")
		self.assertNotIn("milestone_id", post.call_args.kwargs["data"])

		post.reset_mock()
		for not_open in ("990032", "990099"):  # closed, or not synced for this project
			with self.assertRaises(frappe.ValidationError):
				api.create_gitlab_issue(issue.name, milestone=not_open)
		post.assert_not_called()

	def test_dialog_options_come_from_gitlab_labels_and_milestones(self, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project()
		self.gitlab_project("7171", namespace="customer/web")
		self.milestone(990041)
		self.milestone(990042, gitlab_project="7171")
		issue = self.report()

		options = api.get_gitlab_project_options(issue.name, gitlab_project="4242")

		# each label with the colours stored on its GitLab Labels record
		ready = next(l for l in options["labels"] if l.name == "Ready for Dev")
		self.assertEqual((ready.color, ready.text_color),
			frappe.db.get_value("GitLab Labels", "Ready for Dev", ["color", "text_color"]))
		self.assertEqual([m.id for m in options["milestones"] if m.id in (990041, 990042)], [990041])

	def test_patch_links_existing_gitlab_urls(self, _enqueue):
		from phamos.patches.v1_0 import link_gitlab_issues_to_issues

		self.gitlab_project()
		url = "https://git.example.com/phamos/phamos/-/issues/21"
		frappe.get_doc({"doctype": "GitLab Issue", "issue_id": "21", "gitlab_project": "4242",
			"issue_url": url.replace("/issues/", "/work_items/")}).insert(ignore_permissions=True)
		linked = self.report()
		linked.db_set("gitlab_issue_url", url)
		not_synced = self.report()
		not_synced.db_set("gitlab_issue_url", "https://git.example.com/phamos/phamos/-/issues/22")

		link_gitlab_issues_to_issues.execute()

		self.assertEqual(frappe.db.get_value("GitLab Issue", "4242-21", "issue"), linked.name)
		self.assertFalse(frappe.db.exists("GitLab Issue", {"issue": not_synced.name}))

	def test_desk_list_needs_read_permission_on_the_issue(self, _enqueue):
		from phamos.phriend.gitlab_issues import get_issue_gitlab

		self.gitlab_project()
		issue = self.report()
		frappe.get_doc({"doctype": "GitLab Issue", "issue_id": "31", "gitlab_project": "4242", "issue": issue.name,
			"title": "Linked", "issue_url": "https://git.example.com/phamos/phamos/-/issues/31"}).insert(ignore_permissions=True)

		self.assertEqual([row["title"] for row in get_issue_gitlab(issue.name)], ["Linked"])
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			get_issue_gitlab(issue.name)

	def test_issue_connections_count_its_gitlab_issues(self, _enqueue):
		from frappe.desk.notifications import get_open_count

		self.gitlab_project()
		issue = self.report()
		for iid in ("32", "33"):
			frappe.get_doc({"doctype": "GitLab Issue", "issue_id": iid, "gitlab_project": "4242", "issue": issue.name,
				"title": f"Linked {iid}", "issue_url": f"https://git.example.com/phamos/phamos/-/issues/{iid}"}).insert(ignore_permissions=True)

		dashboard = frappe.get_meta("Issue").get_dashboard_data()
		self.assertIn({"label": "GitLab", "items": ["GitLab Issue"]}, dashboard.transactions)
		self.assertIn("Task", [item for group in dashboard.transactions for item in group["items"]])  # ERPNext's stays
		counts = get_open_count("Issue", issue.name)["count"]["external_links_found"]
		self.assertEqual([row["count"] for row in counts if row["doctype"] == "GitLab Issue"], [2])

	@patch("phamos.phriend.api.requests.post")
	@patch("phamos.phriend.api.get_decrypted_password", return_value="glpat-from-gitlab-settings")
	def test_gitlab_token_falls_back_to_gitlab_settings(self, _password, post, _enqueue):
		self.set_settings(gitlab_token=None)
		self.gitlab_project()
		issue = self.report()
		post.return_value = response(json={"web_url": "https://git.example.com/x", "iid": 1})

		api.create_gitlab_issue(issue.name)

		self.assertEqual(post.call_args.kwargs["headers"], {"PRIVATE-TOKEN": "glpat-from-gitlab-settings"})

	@patch("phamos.phriend.api.requests.post")
	def test_token_without_api_scope_gets_a_clear_message(self, post, _enqueue):
		self.set_settings(gitlab_token="glpat-read-only")
		self.gitlab_project()
		issue = self.report()
		post.return_value = response(status=403, json={"error": "insufficient_scope"})

		with self.assertRaises(frappe.ValidationError) as raised:
			api.create_gitlab_issue(issue.name)

		self.assertIn("api", str(raised.exception))
		self.assertFalse(frappe.db.get_value("Issue", issue.name, "gitlab_issue_url"))

	# ---- the GitLab issue's author is the reporter, not the token's owner (Sudo)

	@patch("phamos.phriend.api.requests.get")
	@patch("phamos.phriend.api.requests.post")
	def test_gitlab_issue_is_created_as_the_reporter(self, post, get, _enqueue):
		self.set_settings(gitlab_token="glpat-admin")
		self.gitlab_project()
		issue = self.report(screenshot=PNG)
		frappe.db.set_value("Issue", issue.name, "phriend_reported_by", "Dev.One@example.com")
		get.return_value = response(json=[{"username": "devone2", "email": "devone2@example.com"},
			{"username": "devone", "email": "dev.one@example.com"}])
		post.side_effect = [response(json={"markdown": "![shot](/uploads/x/shot.png)"}), response(json=self.created(7))]

		api.create_gitlab_issue(issue.name)

		self.assertEqual(get.call_args.args[0], "https://git.example.com/api/v4/users")
		self.assertEqual(get.call_args.kwargs["params"], {"search": "dev.one@example.com"})
		upload, create = post.call_args_list
		self.assertEqual(upload.kwargs["headers"], {"PRIVATE-TOKEN": "glpat-admin", "Sudo": "devone"})
		self.assertEqual(create.kwargs["headers"], {"PRIVATE-TOKEN": "glpat-admin", "Sudo": "devone"})

	@patch("phamos.phriend.api.requests.get")
	@patch("phamos.phriend.api.requests.post")
	def test_reporter_is_found_by_the_reported_by_name_first(self, post, get, _enqueue):
		# ERPNext and GitLab emails can differ (#2121 on develop): the "Reported by" name decides first
		self.set_settings(gitlab_token="glpat-admin")
		self.gitlab_project()
		issue = self.report()
		frappe.db.set_value("Issue", issue.name, {"phriend_reported_by": "gunther@example.com",
			"phriend_reported_by_name": "Gunther Schmidt"})
		get.return_value = response(json=[
			{"username": "Gunthers.Cursor.Agent", "name": "Gunthers.Cursor.Agent", "state": "active"},
			{"username": "gunther.schmidt", "name": "gunther  schmidt", "state": "active"}])
		post.return_value = response(json=self.created(10))

		api.create_gitlab_issue(issue.name)

		get.assert_called_once()
		self.assertEqual(get.call_args.kwargs["params"], {"search": "Gunther Schmidt"})
		self.assertEqual(post.call_args.kwargs["headers"], {"PRIVATE-TOKEN": "glpat-admin", "Sudo": "gunther.schmidt"})

	@patch("phamos.phriend.api.requests.get")
	@patch("phamos.phriend.api.requests.post")
	def test_a_name_shared_by_two_gitlab_users_or_a_blocked_one_falls_back_to_the_email(self, post, get, _enqueue):
		self.set_settings(gitlab_token="glpat-admin")
		self.gitlab_project()
		issue = self.report()
		frappe.db.set_value("Issue", issue.name, {"phriend_reported_by": "gunther@example.com",
			"phriend_reported_by_name": "Gunther Schmidt"})
		post.return_value = response(json=self.created(11))
		twins = [{"username": "gs1", "name": "Gunther Schmidt", "state": "active"},
			{"username": "gs2", "name": "Gunther Schmidt", "state": "active"}]
		blocked = [{"username": "gs1", "name": "Gunther Schmidt", "state": "blocked"}]
		by_email = [{"username": "gs2", "email": "gunther@example.com"}]

		for users, email_users, sudo in ((twins, [], None), (blocked, [], None), (twins, by_email, "gs2")):
			get.reset_mock()
			get.side_effect = [response(json=users), response(json=email_users)]
			api.create_gitlab_issue(issue.name)
			self.assertEqual([c.kwargs["params"] for c in get.call_args_list],
				[{"search": "Gunther Schmidt"}, {"search": "gunther@example.com"}])
			expected = {"PRIVATE-TOKEN": "glpat-admin", **({"Sudo": sudo} if sudo else {})}
			self.assertEqual(post.call_args.kwargs["headers"], expected)

	@patch("phamos.phriend.api.requests.get")
	@patch("phamos.phriend.api.requests.post")
	def test_reporter_without_a_gitlab_user_falls_back_to_the_token_owner(self, post, get, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project()
		issue = self.report()
		frappe.db.set_value("Issue", issue.name, {"phriend_reported_by": "nobody@example.com",
			"phriend_reported_by_name": "No Body"})
		post.return_value = response(json=self.created(8))

		for answer in (response(json=[]), response(status=403), ConnectionError("down")):
			get.reset_mock()
			get.return_value, get.side_effect = (None, answer) if isinstance(answer, Exception) else (answer, None)
			api.create_gitlab_issue(issue.name)
			# the email search, then the name search
			self.assertEqual(get.call_count, 2)
			self.assertEqual(post.call_args.kwargs["headers"], {"PRIVATE-TOKEN": "glpat-test"})

	@patch("phamos.phriend.api.requests.get")
	@patch("phamos.phriend.api.requests.post")
	def test_administrator_reports_skip_the_user_lookup(self, post, get, _enqueue):
		self.set_settings(gitlab_token="glpat-test")
		self.gitlab_project()
		issue = self.report()  # reported by Administrator
		post.return_value = response(json=self.created(9))

		api.create_gitlab_issue(issue.name)

		get.assert_not_called()
		self.assertEqual(post.call_args.kwargs["headers"], {"PRIVATE-TOKEN": "glpat-test"})

	@patch("phamos.phriend.api.requests.get")
	@patch("phamos.phriend.api.requests.post")
	def test_token_without_sudo_gets_a_clear_message(self, post, get, _enqueue):
		self.set_settings(gitlab_token="glpat-not-admin")
		self.gitlab_project()
		issue = self.report()
		frappe.db.set_value("Issue", issue.name, "phriend_reported_by", "dev.one@example.com")
		get.return_value = response(json=[{"username": "devone", "email": "dev.one@example.com"}])
		post.return_value = response(status=403, json={"message": "403 Forbidden - Must be admin to use sudo"})

		with self.assertRaises(frappe.ValidationError) as raised:
			api.create_gitlab_issue(issue.name)

		self.assertIn("admin", str(raised.exception))
		self.assertIn("devone", str(raised.exception))
		self.assertFalse(frappe.db.get_value("Issue", issue.name, "gitlab_issue_url"))

	@patch("phamos.phriend.api.requests.get")
	@patch("phamos.phriend.api.requests.post")
	def test_missing_scope_with_sudo_names_both_scopes(self, post, get, _enqueue):
		self.set_settings(gitlab_token="glpat-no-sudo")
		self.gitlab_project()
		issue = self.report()
		frappe.db.set_value("Issue", issue.name, "phriend_reported_by", "dev.one@example.com")
		get.return_value = response(json=[{"username": "devone", "email": "dev.one@example.com"}])
		post.return_value = response(status=403, json={"error": "insufficient_scope"})

		with self.assertRaises(frappe.ValidationError) as raised:
			api.create_gitlab_issue(issue.name)

		self.assertIn("<b>api</b> or <b>sudo</b>", str(raised.exception))

	@patch("phamos.phriend.api.requests.get")
	@patch("phamos.phriend.api.requests.post")
	def test_expired_token_with_sudo_gets_the_plain_message(self, post, get, _enqueue):
		self.set_settings(gitlab_token="glpat-expired")
		self.gitlab_project()
		issue = self.report()
		frappe.db.set_value("Issue", issue.name, "phriend_reported_by", "dev.one@example.com")
		get.return_value = response(json=[{"username": "devone", "email": "dev.one@example.com"}])
		post.return_value = response(status=401, json={"message": "401 Unauthorized"})

		with self.assertRaises(frappe.ValidationError) as raised:
			api.create_gitlab_issue(issue.name)

		self.assertIn("(401): 401 Unauthorized", str(raised.exception))
		self.assertNotIn("sudo", str(raised.exception))


# ---- the report on the cockpit Issue page (#1901)


@patch("frappe.enqueue")
class TestPhriendIssuePage(FrappeTestCase):
	# same set-up as TestPhriend; borrowed, not inherited, so its tests don't run twice
	setUpClass = TestPhriend.setUpClass
	setUp = TestPhriend.setUp
	tearDown = TestPhriend.tearDown
	set_settings = TestPhriend.set_settings
	report = TestPhriend.report
	implementation = TestPhriend.implementation

	def test_cockpit_issue_carries_the_report(self, _enqueue):
		from phamos.api import personal_cockpit

		self.set_settings(assign_to="Administrator")
		context = {
			"app": "Personal Cockpit", "viewport": "1440x900 @1x", "browser": "Chrome 156, macOS",
			"versions": {"phamos": "15.140.0"}, "user": "someone@example.com", "secret": "x",
			"recent_errors": [{"type": "error", "message": "boom", "cookie": "sid=1"}],
			"failed_requests": [{"url": "/api/method/x", "status": 500, "message": "Server Error"}],
		}
		issue = self.report(context=json.dumps(context), screenshot=PNG)

		block = personal_cockpit.get_issue(issue.name)["phriend"]

		self.assertEqual(block["type"], "Bug")
		self.assertEqual(block["reported_by"], "Administrator")
		self.assertTrue(block["screenshot"].startswith("/private/files/"))
		# a link on this site, whatever host the browser used
		self.assertEqual(block["page_url"], "/app/user/Administrator")
		self.assertEqual(block["ref_url"], "/app/user/Administrator")
		details = block["details"]
		self.assertEqual(details["browser"], "Chrome 156, macOS")
		self.assertEqual(details["versions"], {"phamos": "15.140.0"})
		# only the known keys of the context and of each entry go out
		self.assertNotIn("user", details)
		self.assertNotIn("secret", details)
		self.assertEqual(details["recent_errors"], [{"type": "error", "message": "boom"}])
		self.assertEqual(details["failed_requests"][0]["status"], "500")

	def test_cockpit_issue_lists_its_gitlab_issues(self, _enqueue):
		from phamos.api import personal_cockpit

		self.set_settings(assign_to="Administrator")
		TestPhriend.gitlab_project(self)
		issue = frappe.get_doc({"doctype": "Issue", "subject": "Plain issue"}).insert(ignore_permissions=True)
		frappe.get_doc({"doctype": "GitLab Issue", "issue_id": "41", "gitlab_project": "4242", "issue": issue.name,
			"title": "Linked", "state": "opened", "labels": "Testing",
			"issue_url": "https://git.example.com/phamos/phamos/-/issues/41"}).insert(ignore_permissions=True)

		detail = personal_cockpit.get_issue(issue.name)

		self.assertIsNone(detail["phriend"])
		self.assertEqual(detail["gitlab_issues"], [{"name": "4242-41", "reference": "phamos/phamos#41", "title": "Linked",
			"state": "opened", "labels": ["Testing"], "url": "https://git.example.com/phamos/phamos/-/issues/41",
			"assignee": ""}])

	def test_issue_not_from_phriend_has_no_report(self, _enqueue):
		from phamos.api import department_cockpit as dc

		issue = frappe.get_doc({"doctype": "Issue", "subject": "Plain issue"}).insert()
		self.assertIsNone(dc._serialize_issue_detail(issue)["phriend"])

	def test_list_rows_mark_phriend_reports(self, _enqueue):
		from phamos.api.issue_common import LIST_FIELDS, _serialize_issue_row

		reported = self.report()
		plain = frappe.get_doc({"doctype": "Issue", "subject": "Plain issue"}).insert()
		rows = frappe.get_list("Issue", filters={"name": ("in", [reported.name, plain.name])}, fields=LIST_FIELDS)
		marks = {r.name: _serialize_issue_row(r)["phriend_type"] for r in rows}
		self.assertEqual(marks, {reported.name: "Bug", plain.name: None})

	def test_page_link_is_only_a_web_link(self, _enqueue):
		from phamos.phriend.report import issue_report

		for url in ("javascript:alert(1)", "data:text/html,x", "/app/user"):
			self.assertIsNone(issue_report(self.report(page_url=url))["page_url"], url)
		# another host can't be reached through the link (review of !1164)
		for url in (
			"https://evil.example/login?next=1#top",
			"https://evil.example//evil.example/x",
			"https://evil.example/\\evil.example/x",
			"https://evil.example/\\/evil.example",
			"https://evil.example/\t/evil.example",
			"https://evil.example/\n\\evil.example",
		):
			link = issue_report(self.report(page_url=url))["page_url"]
			self.assertTrue(link.startswith("/") and link[1:2] not in ("/", "\\"), repr(link))
			self.assertNotIn("\\", link)
		self.assertEqual(issue_report(self.report(page_url="https://evil.example/login?next=1#top"))["page_url"],
			"/login?next=1#top")

	def test_versions_are_capped(self, _enqueue):
		from phamos.phriend.report import MAX_VERSIONS, issue_report

		many = {f"app{i}": "1.0" for i in range(MAX_VERSIONS + 10)}
		issue = self.report(context=json.dumps({"versions": many}))
		self.assertEqual(len(issue_report(issue)["details"]["versions"]), MAX_VERSIONS)

	def test_old_reports_and_broken_context_still_show(self, _enqueue):
		from phamos.phriend.report import issue_report

		ua = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
			"Chrome/156.0.0.0 Safari/537.36")
		old = self.report(context=json.dumps({"user_agent": ua}))
		# the cockpit gets browser and system only, as newer reports store it
		self.assertEqual(issue_report(old)["details"]["browser"], "Chrome 156, macOS")
		frappe.db.set_value("Issue", old.name, "phriend_context", "not json")
		old.reload()
		self.assertEqual(issue_report(old)["details"]["recent_errors"], [])
