"""Configurator catalog (phamos/phamos#2244).

bench --site <site> run-tests --app phamos --module phamos.tests.test_configurator_catalog
"""

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.configurator import catalog
from phamos.patches.v1_0 import seed_configurator_catalog

PREFIX = "_Test Cfg "
STAFF = "configurator-staff@example.com"


def _module(name, depends_on=(), **values):
	"""An Implementation Module; ``depends_on`` is a list of module names (strength High)."""
	name = PREFIX + name
	if frappe.db.exists("Implementation Module", name):
		frappe.delete_doc("Implementation Module", name, force=True)
	doc = frappe.get_doc({"doctype": "Implementation Module", "module_name": name, **values})
	for module in depends_on:
		doc.append("depends_on", {"module": module, "strength": "High", "reason_en": "Because.", "reason_de": "Weil."})
	return doc.insert(ignore_permissions=True)


def _implementation(name, status, modules):
	"""An Implementation written directly (its hooks are not needed here) with Implementation Items."""
	name = PREFIX + name
	frappe.get_doc({"doctype": "Implementation", "name": name, "customer": "_Test Customer", "status": status}).db_insert()
	for idx, module in enumerate(modules, 1):
		frappe.get_doc({"doctype": "Implementation Item", "name": frappe.generate_hash(length=10), "parent": name,
			"parenttype": "Implementation", "parentfield": "modules", "idx": idx, "module": module}).db_insert()
	return name


class TestConfiguratorCatalog(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("configurator_catalog")
		catalog.clear_popularity_cache()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="configurator_catalog")
		catalog.clear_popularity_cache()

	# --- dependencies ---------------------------------------------------------------------------

	def test_self_dependency_rejected(self):
		doc = _module("Self")
		doc.append("depends_on", {"module": doc.name, "strength": "Low", "reason_en": "x", "reason_de": "x"})
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_duplicate_rows_rejected(self):
		other = _module("Target").name
		doc = _module("Twice")
		for _i in range(2):
			doc.append("depends_on", {"module": other, "strength": "Low", "reason_en": "x", "reason_de": "x"})
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_direct_cycle_rejected_naming_both(self):
		a = _module("A")
		b = _module("B", depends_on=[a.name])
		a.append("depends_on", {"module": b.name, "strength": "Medium", "reason_en": "x", "reason_de": "x"})
		with self.assertRaises(frappe.ValidationError) as ctx:
			a.save()
		self.assertIn(a.name, str(ctx.exception))
		self.assertIn(b.name, str(ctx.exception))

	def test_valid_dependency_saves(self):
		a = _module("Base")
		b = _module("Uses Base", depends_on=[a.name])
		self.assertEqual([r.module for r in b.depends_on], [a.name])

	# --- popularity -----------------------------------------------------------------------------

	def test_popularity_label_per_threshold(self):
		self.assertEqual(catalog.popularity_label(1), catalog.LABEL_MOST)
		self.assertEqual(catalog.popularity_label(catalog.MOST_THRESHOLD), catalog.LABEL_MOST)
		self.assertEqual(catalog.popularity_label(0.49), catalog.LABEL_OFTEN)
		self.assertEqual(catalog.popularity_label(catalog.OFTEN_THRESHOLD), catalog.LABEL_OFTEN)
		self.assertEqual(catalog.popularity_label(0.19), catalog.LABEL_SOMETIMES)
		self.assertEqual(catalog.popularity_label(0.001), catalog.LABEL_SOMETIMES)
		self.assertIsNone(catalog.popularity_label(0))

	def test_cancelled_implementations_dont_count(self):
		module = _module("Popular").name
		_implementation("Open", "Open", [module, module])  # listed twice: still one Implementation
		_implementation("Cancelled", "Cancelled", [module])
		total = frappe.db.sql(
			"select count(*) from `tabImplementation` where ifnull(status, '') != 'Cancelled'")[0][0]
		pop = catalog.popularity(module)
		self.assertEqual(pop.count, 1)
		self.assertAlmostEqual(pop.share, 1 / total)

	def test_implementation_without_status_counts_in_total_and_module(self):
		module = _module("No status").name
		name = _implementation("No status", "Open", [module])
		frappe.db.sql("update `tabImplementation` set status = NULL where name = %s", name)
		total = frappe.db.sql(
			"select count(*) from `tabImplementation` where ifnull(status, '') != 'Cancelled'")[0][0]
		pop = catalog.popularity(module)
		self.assertEqual(pop.count, 1)
		self.assertAlmostEqual(pop.share, 1 / total, msg="total and module count use the same condition")

	def test_popularity_is_cached_until_cleared(self):
		module = _module("Cached").name
		self.assertEqual(catalog.popularity(module).count, 0)
		_implementation("Later", "Open", [module])
		self.assertEqual(catalog.popularity(module).count, 0)
		catalog.clear_popularity_cache()
		self.assertEqual(catalog.popularity(module).count, 1)

	# --- catalog --------------------------------------------------------------------------------

	def _offered_with_one_implementation(self):
		base = _module("Offered Base", offered_in_configurator=1, configurator_sort=-2).name
		module = _module("Offered", depends_on=[base], offered_in_configurator=1, configurator_sort=-1,
			short_description_en="English card", short_description_de="Deutsche Karte").name
		_implementation("For Offered", "Open", [module])
		return base, module

	def test_guest_gets_label_but_no_counts(self):
		_base, module = self._offered_with_one_implementation()
		frappe.set_user("Guest")
		entry = next(e for e in catalog.get_catalog("de") if e.name == module)
		self.assertNotIn("popularity_count", entry)
		self.assertNotIn("popularity_share", entry)
		self.assertTrue(entry.popularity)
		self.assertEqual(entry.short_description, "Deutsche Karte")
		self.assertEqual(entry.dependencies[0]["reason"], "Weil.")

	def test_staff_get_counts(self):
		_base, module = self._offered_with_one_implementation()
		if not frappe.db.exists("User", STAFF):
			frappe.get_doc({"doctype": "User", "email": STAFF, "first_name": "Configurator", "send_welcome_email": 0,
				"roles": [{"role": "phamos Implementation"}]}).insert(ignore_permissions=True)
		frappe.set_user(STAFF)
		entry = next(e for e in catalog.get_catalog("en") if e.name == module)
		self.assertEqual(entry.popularity_count, 1)
		self.assertEqual(entry.short_description, "English card")

	def test_catalog_order_and_offered_only(self):
		base, module = self._offered_with_one_implementation()
		hidden = _module("Hidden").name
		names = [e.name for e in catalog.get_catalog("en")]
		self.assertNotIn(hidden, names)
		self.assertLess(names.index(base), names.index(module))

	# --- seed patch -----------------------------------------------------------------------------

	def test_seed_runs_twice_without_changing_edits(self):
		seed_configurator_catalog.execute()
		self.assertTrue(frappe.db.exists("Implementation Module", "ALYF E-Invoice"))
		if not frappe.db.exists("Implementation Module", "Sales"):
			self.skipTest("no Sales module on this site")
		sales = frappe.get_doc("Implementation Module", "Sales")
		self.assertTrue(sales.depends_on)
		sales.short_description_en = "Edited by hand."
		sales.depends_on[0].reason_en = "Edited reason."
		rows = len(sales.depends_on)
		sales.save()

		seed_configurator_catalog.execute()
		sales.reload()
		self.assertEqual(sales.short_description_en, "Edited by hand.")
		self.assertEqual(sales.depends_on[0].reason_en, "Edited reason.")
		self.assertEqual(len(sales.depends_on), rows)
		self.assertEqual(frappe.db.count("Implementation Module", {"name": "ALYF E-Invoice"}), 1)

	def test_seed_has_no_cycles(self):
		pairs = {(m, d[0]) for m, deps in seed_configurator_catalog.DEPENDENCIES.items() for d in deps}
		self.assertFalse({(a, b) for a, b in pairs if (b, a) in pairs})

	# --- module page ----------------------------------------------------------------------------

	def test_module_page_shows_dependencies_and_label_without_numbers(self):
		from phamos.web_profile import sections

		seed_configurator_catalog.execute()
		sections.clear_items()
		item = sections.find_item("modules", "sales", "en")
		if not item:
			self.skipTest("no published Sales module page on this site")
		_implementation("Sales Page", "Open", ["Sales"])
		catalog.clear_popularity_cache()
		profile = sections.build_profile(item, "en")
		block = next(b for b in profile["related"] if b["title"] == "Works best together with")
		self.assertIn("Accounting", [t.title for t in block["tiles"]])
		self.assertIn("Invoices from sales orders are posted in Accounting.", [t.subtitle for t in block["tiles"]])
		fact = next(f for f in profile["facts"] if f["label"] == "Popularity")
		self.assertIn(fact["value"], (catalog.LABEL_MOST, catalog.LABEL_OFTEN, catalog.LABEL_SOMETIMES))
		self.assertFalse(any(ch.isdigit() for ch in fact["value"]))
