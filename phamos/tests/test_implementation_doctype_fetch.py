"""Fetch doctypes into the Implementation Doctype library (phamos/phamos#2267). The repository is faked.

bench --site <site> run-tests --app phamos --module phamos.tests.test_implementation_doctype_fetch
"""

import json
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.implementation import doctype_fetch as fetch

MODULE = "_Test Lib Stock"
APP = "testapp"
URL = "https://github.com/acme/testapp/tree/version-15/testapp/stock"


def _doctype(name, fields=(), **flags):
	return json.dumps({"doctype": "DocType", "name": name, "fields": list(fields), **flags})


def _link(options):
	return {"fieldname": options.lower(), "fieldtype": "Link", "options": options}


def _path(name, folder="testapp/stock"):
	scrubbed = frappe.scrub(name)
	return f"{folder}/doctype/{scrubbed}/{scrubbed}.json"


class FakeSource:
	"""A repository as {path: text}."""

	def __init__(self, files):
		self.files = files
		self.reads = 0

	def paths(self):
		return list(self.files)

	def read(self, path):
		self.reads += 1
		return self.files[path]


class BrokenSource(FakeSource):
	def paths(self):
		raise fetch.FetchError("offline")


def _repo(*, with_bin=True, item_description="An article you buy or sell."):
	files = {
		_path("Item"): _doctype("Item", [_link("Item Group"), _link("UOM"),
			{"fieldname": "taxes", "fieldtype": "Table", "options": "Item Tax"}], description=item_description),
		_path("Item Tax"): _doctype("Item Tax", [_link("Item Tax Template")], istable=1),
		_path("Stock Settings"): _doctype("Stock Settings", issingle=1),
		_path("Warehouse"): _doctype("Warehouse", [_link("Company"), _link("Warehouse")]),
		_path("Company", folder="testapp/setup"): _doctype("Company"),  # outside the module folder
		"testapp/stock/report/stock_ledger/stock_ledger.json": "{}",  # a report, not a doctype
	}
	if with_bin:
		files[_path("Bin")] = _doctype("Bin", [_link("Item"), _link("Warehouse")])
	return files


def _entry(doctype):
	return frappe.get_doc("Implementation Doctype", f"{doctype} · {APP}")


class TestImplementationDoctypeFetch(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("doctype_fetch")
		if not frappe.db.exists("Implementation Module", MODULE):
			frappe.get_doc({"doctype": "Implementation Module", "module_name": MODULE, "repository_url": URL}).insert(
				ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="doctype_fetch")

	# --- links ---------------------------------------------------------------------------------------

	def test_parse_github_and_gitlab_links(self):
		link = fetch.parse_link(URL)
		self.assertEqual((link.project, link.branch, link.path, link.app, link.github),
			("acme/testapp", "version-15", "testapp/stock", "testapp", True))
		link = fetch.parse_link("https://github.com/alyf-de/eu_einvoice")
		self.assertEqual((link.branch, link.path, link.app), ("", "", "eu_einvoice"))
		link = fetch.parse_link("https://git.phamos.eu/phamos/phamos/-/tree/develop/phamos/configurator")
		self.assertEqual((link.host, link.project, link.branch, link.path, link.github),
			("git.phamos.eu", "phamos/phamos", "develop", "phamos/configurator", False))
		self.assertRaises(fetch.FetchError, fetch.parse_link, "not a link")

	# --- what is pulled ------------------------------------------------------------------------------

	def test_child_tables_and_other_folders_are_skipped_singles_kept(self):
		result = fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		names = set(frappe.get_all("Implementation Doctype", filters={"module": MODULE}, pluck="doctype_name"))
		self.assertEqual(names, {"Item", "Warehouse", "Bin", "Stock Settings"})
		self.assertTrue(result.startswith("4 doctypes"))
		item = _entry("Item")
		self.assertEqual((item.kind, item.app, item.description_source), (fetch.KIND, APP, "Doctype"))
		self.assertIn("buy or sell", item.description)
		self.assertTrue(item.last_seen)
		self.assertEqual(frappe.db.get_value("Implementation Module", MODULE, "doctypes_fetch_result"), result)

	def test_links_to_include_child_tables_and_not_itself(self):
		fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		self.assertEqual(json.loads(_entry("Item").links_to), ["Item Group", "Item Tax Template", "UOM"])
		self.assertEqual(json.loads(_entry("Warehouse").links_to), ["Company"])

	# --- second fetch --------------------------------------------------------------------------------

	def test_hand_written_description_is_kept(self):
		fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		item = _entry("Item")
		item.description = "<p>Our text.</p>"
		item.save()
		self.assertEqual(item.description_source, "phamos", "a hand edit makes it phamos")
		fetch.fetch_module(MODULE, source=FakeSource(_repo(item_description="Changed upstream.")))
		item.reload()
		self.assertEqual((item.description, item.description_source), ("<p>Our text.</p>", "phamos"))

	def test_description_from_the_doctype_follows_upstream(self):
		fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		fetch.fetch_module(MODULE, source=FakeSource(_repo(item_description="Changed upstream.")))
		self.assertEqual(_entry("Item").description, "Changed upstream.")

	def test_ai_text_is_kept(self):
		fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		warehouse = _entry("Warehouse")
		warehouse.description = "Where stock is kept."
		warehouse.description_source = "AI"
		warehouse.flags.keep_description_source = True
		warehouse.save()
		self.assertEqual(_entry("Warehouse").description_source, "AI")
		fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		self.assertEqual(_entry("Warehouse").description_source, "AI")

	def test_unchanged_doctypes_only_get_last_seen(self):
		fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		versions = frappe.db.count("Version", {"ref_doctype": "Implementation Doctype"})
		result = fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		self.assertIn("0 new, 0 changed", result)
		self.assertEqual(frappe.db.count("Version", {"ref_doctype": "Implementation Doctype"}), versions)

	def test_missing_doctype_is_retired_and_comes_back(self):
		fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		result = fetch.fetch_module(MODULE, source=FakeSource(_repo(with_bin=False)))
		self.assertIn("1 retired", result)
		self.assertEqual(_entry("Bin").retired, 1)
		self.assertTrue(frappe.db.exists("Implementation Doctype", f"Bin · {APP}"), "never deleted")
		fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		self.assertEqual(_entry("Bin").retired, 0)

	def test_failed_fetch_retires_nothing(self):
		fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		self.assertRaises(fetch.FetchError, fetch.fetch_module, MODULE, source=BrokenSource({}))
		self.assertRaises(fetch.FetchError, fetch.fetch_module, MODULE, source=FakeSource({}))
		self.assertEqual(frappe.db.count("Implementation Doctype", {"module": MODULE, "retired": 1}), 0)

	def test_ai_description_where_the_doctype_has_none(self):
		texts = {f"Warehouse · {APP}": "Where stock is kept.", f"Item · {APP}": "Not used: Item has its own."}
		with patch.object(fetch, "ai_descriptions", return_value=texts):
			fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		warehouse, item = _entry("Warehouse"), _entry("Item")
		self.assertEqual((warehouse.description, warehouse.description_source), ("Where stock is kept.", "AI"))
		self.assertEqual(item.description_source, "Doctype")
		self.assertFalse(_entry("Bin").description_source, "no text for Bin")

	def test_ai_description_added_to_an_existing_empty_entry(self):
		fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		with patch.object(fetch, "ai_descriptions", return_value={f"Bin · {APP}": "Stock per item and warehouse."}):
			fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		self.assertEqual(_entry("Bin").description_source, "AI")

	# --- review findings ---------------------------------------------------------------------------

	def test_only_github_and_the_settings_gitlab_are_read(self):
		self.assertIsInstance(fetch.source_for(fetch.parse_link(URL)), fetch.GitHubSource)
		self.assertRaises(fetch.FetchError, fetch.source_for, fetch.parse_link("http://169.254.169.254/latest/meta-data"))
		self.assertRaises(fetch.FetchError, fetch.source_for, fetch.parse_link("https://gitlab.example.com/acme/app"))
		with patch.object(fetch, "_gitlab_host", return_value="git.example.org"):
			self.assertIsInstance(fetch.source_for(fetch.parse_link("https://git.example.org/acme/app")),
				fetch.GitLabSource)

	def test_older_entry_with_text_but_no_source_keeps_its_text(self):
		entry = frappe.get_doc({"doctype": "Implementation Doctype", "doctype_name": "Item", "app": APP,
			"kind": fetch.KIND, "description": "<p>Written before #2267.</p>"})
		entry.flags.keep_description_source = True
		entry.insert(ignore_permissions=True)
		self.assertFalse(entry.description_source)
		fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		entry.reload()
		self.assertEqual(entry.description, "<p>Written before #2267.</p>")

	def test_unchanged_save_keeps_the_source(self):
		fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		item = _entry("Item")
		item.description = f"<div class=\"ql-editor read-mode\"><p>{item.description}</p></div>"  # re-wrapped
		item.reusable = 1
		item.save()
		self.assertEqual(item.description_source, "Doctype")

	# --- forms ---------------------------------------------------------------------------------------

	def test_modules_touched_own_module_first(self):
		fetch.fetch_module(MODULE, source=FakeSource(_repo()))
		other = frappe.get_doc({"doctype": "Implementation Doctype", "doctype_name": "_Test Lib Invoice", "app": APP,
			"kind": fetch.KIND, "module": "Accounting" if frappe.db.exists("Implementation Module", "Accounting")
			else None}).insert(ignore_permissions=True)
		feature = frappe.new_doc("Implementation Feature")
		feature.module = other.module
		for name in (other.name, f"Item · {APP}", f"Warehouse · {APP}"):
			feature.append("doctypes", {"implementation_doctype": name})
		groups = feature.modules_touched()
		self.assertEqual(groups[0]["module"], other.module or "")
		self.assertEqual(groups[0]["doctypes"], ["_Test Lib Invoice"])
		stock = next(g for g in groups if g["module"] == MODULE)
		self.assertEqual((stock["own"], stock["doctypes"]), (False, ["Item", "Warehouse"]))

	def test_hand_edit_sets_source_phamos(self):
		entry = frappe.get_doc({"doctype": "Implementation Doctype", "doctype_name": "_Test Lib Hand", "app": APP,
			"kind": fetch.KIND, "description": "Written by hand."}).insert(ignore_permissions=True)
		self.assertEqual(entry.description_source, "phamos")
