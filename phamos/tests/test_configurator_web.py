"""Configurator page and its guest endpoint (phamos/phamos#2246).

bench --site <site> run-tests --app phamos --module phamos.tests.test_configurator_web
"""

from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase, rate_limit_key

from phamos.configurator import catalog, web
from phamos.tests.test_configurator_catalog import PREFIX, _implementation, _module
from phamos.www import configurator as page


SALES = "configurator-sales@example.com"
CUSTOMER = "configurator-customer@example.com"
CMD = "phamos.configurator.web.get_catalog"
SETTINGS_FIELDS = ("guests_enabled", "hosting_item_group", "sla_item_group")
IP = "203.0.113.46"


def _user(email, roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc({"doctype": "User", "email": email, "first_name": "Configurator", "send_welcome_email": 0,
			"roles": [{"role": role} for role in roles]}).insert(ignore_permissions=True)
	return email


def _item_group(name, parent="All Item Groups", is_group=1):
	name = PREFIX + name
	if not frappe.db.exists("Item Group", name):
		frappe.get_doc({"doctype": "Item Group", "item_group_name": name, "parent_item_group": parent,
			"is_group": is_group}).insert(ignore_permissions=True)
	return name


def _item(code, group, description=None, disabled=0):
	code = PREFIX + code
	frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": code, "item_group": group,
		"stock_uom": "Nos", "is_stock_item": 0, "description": description or code, "disabled": disabled,
		"standard_rate": 0}).insert(ignore_permissions=True)
	return code


class TestConfiguratorWeb(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.settings = {f: frappe.db.get_single_value("Configurator Settings", f) for f in SETTINGS_FIELDS}
		frappe.db.savepoint("configurator_web")
		catalog.clear_popularity_cache()
		hosting = _item_group("Hosting")
		hosting_sub = _item_group("Hosting Managed", parent=hosting, is_group=0)
		sla = _item_group("SLA")
		self.hosting = _item("Cloud", hosting, "<p>Hosted by us &amp; backed up</p>")
		self.hosting_sub = _item("Managed", hosting_sub)
		self.hosting_disabled = _item("Old Server", hosting, disabled=1)
		self.sla = _item("Gold", sla)
		self.other = _item("Unrelated", _item_group("Other", is_group=0))
		frappe.db.set_single_value("Configurator Settings", {
			"hosting_item_group": hosting, "sla_item_group": sla, "guests_enabled": 1})
		self.offered = _module("Offered", offered_in_configurator=1, kind="ERPNext module").name
		self.hidden = _module("Hidden", offered_in_configurator=0, kind="ERPNext module").name
		_implementation("Web", "Open", [self.offered])

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.local.request = None
		frappe.db.rollback(save_point="configurator_web")
		frappe.db.set_single_value("Configurator Settings", self.settings)
		catalog.clear_popularity_cache()

	# --- get_catalog ----------------------------------------------------------------------------

	def test_guest_gets_offered_modules_and_items_without_counts_or_prices(self):
		frappe.set_user("Guest")
		data = web.get_catalog("de")
		names = [m["name"] for m in data["modules"]]
		self.assertIn(self.offered, names)
		self.assertNotIn(self.hidden, names)
		entry = next(m for m in data["modules"] if m["name"] == self.offered)
		self.assertTrue(entry["popularity"], "the public label is there")
		for key in ("popularity_count", "popularity_share"):
			self.assertNotIn(key, entry)

		self.assertEqual([i["name"] for i in data["hosting"]], [self.hosting, self.hosting_sub])
		self.assertEqual([i["name"] for i in data["sla"]], [self.sla])
		for item in data["hosting"] + data["sla"]:
			self.assertEqual(set(item), {"name", "item_name", "description"}, "no prices or other fields")
		self.assertEqual(data["hosting"][0]["description"], "Hosted by us & backed up", "plain text, no HTML")
		self.assertEqual(data["hosting"][1]["description"], "", "a description that repeats the name is left out")

	def test_more_shows_the_published_module_page(self):
		page = {"url": "/de/module/offered", "summary": "Kurz", "complexity": "Medium", "duration": "3–5 Wochen"}
		items = [
			frappe._dict(url=page["url"], summary=page["summary"],
				data={"module": self.offered, "complexity": "Medium", "duration": page["duration"]}),
			frappe._dict(url="/de/module/other", summary="", data={"module": None}),
		]
		frappe.set_user("Guest")
		with patch("phamos.web_profile.sections.get_items", return_value=items) as get_items:
			data = web.get_catalog("de")
		get_items.assert_called_once_with("modules", "de")
		entry = next(m for m in data["modules"] if m["name"] == self.offered)
		self.assertEqual(entry["page"]["url"], page["url"])
		self.assertEqual(entry["page"]["summary"], "Kurz")
		self.assertEqual(entry["page"]["duration"], page["duration"])
		self.assertTrue(entry["page"]["complexity"])
		self.assertEqual(set(entry["page"]), {"url", "summary", "complexity", "duration"})

	def test_no_page_without_a_published_module_page(self):
		frappe.set_user("Guest")
		with patch("phamos.web_profile.sections.get_items", return_value=[]):
			data = web.get_catalog("en")
		entry = next(m for m in data["modules"] if m["name"] == self.offered)
		self.assertIsNone(entry["page"])

	def test_panel_has_the_offered_modules_their_pages_and_german_texts(self):
		items = [frappe._dict(url="/de/module/offered", summary="", data={"module": self.offered})]
		frappe.set_user("Guest")
		with patch("phamos.web_profile.sections.get_items", return_value=items):
			data = web.get_panel("de")
		names = [m["name"] for m in data["modules"]]
		self.assertIn(self.offered, names)
		self.assertNotIn(self.hidden, names)
		entry = next(m for m in data["modules"] if m["name"] == self.offered)
		self.assertEqual(set(entry), {"name", "title", "kind", "short_description", "dependencies", "url"})
		self.assertEqual(entry["url"], "/de/module/offered")
		self.assertEqual(data["url"], "/de/konfigurator")
		self.assertEqual(data["texts"]["title"], "Meine Konfiguration")

	def test_no_panel_while_guests_are_off_also_for_staff(self):
		frappe.db.set_single_value("Configurator Settings", "guests_enabled", 0)
		for user in ("Guest", _user(SALES, ["Sales User"])):
			with self.subTest(user=user):
				frappe.set_user(user)
				self.assertIsNone(web.get_panel("en"))

	def test_items_empty_without_item_groups(self):
		frappe.db.set_single_value("Configurator Settings", {"hosting_item_group": None, "sla_item_group": None})
		frappe.set_user("Guest")
		data = web.get_catalog("en")
		self.assertEqual((data["hosting"], data["sla"]), ([], []))

	def test_guest_refused_while_guests_are_off(self):
		frappe.db.set_single_value("Configurator Settings", "guests_enabled", 0)
		frappe.set_user("Guest")
		self.assertRaises(frappe.PermissionError, web.get_catalog, "en")
		frappe.set_user(_user(CUSTOMER, ["Customer"]))
		self.assertRaises(frappe.PermissionError, web.get_catalog, "en")
		frappe.set_user(_user(SALES, ["Sales User"]))
		self.assertIn(self.offered, [m["name"] for m in web.get_catalog("en")["modules"]])

	def test_rate_limit(self):
		from frappe.utils import set_request

		set_request(method="GET", path=f"/api/method/{CMD}")
		frappe.local.request_ip = IP
		key = rate_limit_key(CMD, IP, 3600)
		frappe.cache.delete(key)
		frappe.set_user("Guest")  # set_user clears form_dict: set the command afterwards
		frappe.form_dict.cmd = CMD
		try:
			frappe.cache.setex(key, 60, 60)  # the hour's 60 requests are used up
			self.assertRaises(frappe.RateLimitExceededError, web.get_catalog, "en")
		finally:
			frappe.cache.delete(key)

	# --- page -----------------------------------------------------------------------------------

	def _context(self, lang="en"):
		frappe.form_dict.lang = lang
		# The page commits the CSRF token of logged-in users; here that would keep the test data.
		with patch.object(frappe.db, "commit"):
			return page.get_context(frappe._dict())

	def test_page_coming_soon_for_guests_while_off(self):
		frappe.db.set_single_value("Configurator Settings", "guests_enabled", 0)
		frappe.set_user("Guest")
		context = self._context("de")
		self.assertTrue(context.coming_soon)
		self.assertEqual(context.template, page.COMING_SOON_TEMPLATE)
		self.assertFalse(context.get("boot"), "no SPA boot on the coming-soon page")
		self.assertEqual(context.lang, "de")

	def test_page_full_for_sales_user_while_off(self):
		frappe.db.set_single_value("Configurator Settings", "guests_enabled", 0)
		frappe.set_user(_user(SALES, ["Sales User"]))
		context = self._context("en")
		self.assertFalse(context.coming_soon)
		self.assertNotIn("template", context)
		boot = frappe.parse_json(context.boot)
		self.assertEqual(boot["lang"], "en")
		self.assertTrue(boot["can_send"])
		self.assertFalse(boot["user"]["is_guest"])

	def test_page_full_for_guests_while_on(self):
		frappe.set_user("Guest")
		context = self._context("de")
		self.assertFalse(context.coming_soon)
		boot = frappe.parse_json(context.boot)
		self.assertTrue(boot["user"]["is_guest"])
		self.assertTrue(boot["can_send"])
		self.assertFalse(boot["staff"])
		messages = boot["__messages"]
		self.assertEqual(messages.get("Download my answers"), "Meine Antworten herunterladen", "German table for the SPA")
		self.assertEqual(messages.get("Scope"), "Umfang", "the cockpit-only word, not Desk's Geltungsbereich")

	def test_page_needs_a_language(self):
		frappe.set_user("Guest")
		frappe.form_dict.lang = None
		self.assertRaises(frappe.Redirect, page.get_context, frappe._dict())
