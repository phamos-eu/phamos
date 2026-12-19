# Copyright (c) 2026, phamos.eu and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

PROJECT = "_T-MIS-PROJ"
MOD = "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary"
_LEGACY = []


def _legacy_table(doctype, link_field):
	"""A stand-in for a child table removed in #1987, as a temporary table: it shadows the real one if
	the site still has it, needs no commit, and disappears with the connection."""
	frappe.db.sql(f"drop temporary table if exists `tab{doctype}`")
	frappe.db.sql(f"""create temporary table `tab{doctype}` (
		name varchar(140) primary key, parent varchar(140), idx int, {link_field} varchar(140))""")
	_LEGACY.append(doctype)


def _drop_legacy_tables():
	while _LEGACY:
		frappe.db.sql(f"drop temporary table if exists `tab{_LEGACY.pop()}`")


class TestMonthlyImplementationSummary(FrappeTestCase):
	"""Timesheet -> Delivery Note stamping when one MIS gets several Delivery Notes.

	Records are written with db_insert (no validation) so the tests only need the rows the
	stamping reads; every test is rolled back."""

	def tearDown(self):
		frappe.db.rollback()

	def _make_mis(self, billable_hours, projects=None):
		projects = projects or [PROJECT] * len(billable_hours)
		names = []
		for i, _hours in enumerate(billable_hours, start=1):
			name = f"_T-MIS-TS-{i}"
			frappe.get_doc({"doctype": "Timesheet", "name": name}).db_insert()
			names.append(name)
		mis = frappe.get_doc({
			"doctype": "Monthly Implementation Summary",
			"name": "_T-MIS-1",
			"timesheets_table": [
				{"timesheet": ts, "project": project, "billable_hours": hours}
				for ts, hours, project in zip(names, billable_hours, projects)
			],
		})
		mis.db_insert()
		mis.set_parent_in_children()
		for row in mis.timesheets_table:
			row.db_insert()
		return mis, names

	def _deliver(self, mis, dn_name, hours, docstatus=0):
		"""What _create_dn_for_so_hours does once the Delivery Note is inserted: the Delivery Note points
		at the MIS, then the MIS stamps its Timesheets."""
		frappe.get_doc({
			"doctype": "Delivery Note", "name": dn_name, "docstatus": docstatus, "project": PROJECT,
			"custom_monthly_implementation_summary": mis.name,
		}).db_insert()
		mis._stamp_timesheets_for_delivered_hours(dn_name, hours, PROJECT)

	def _linked_dns(self, timesheets):
		return [frappe.db.get_value("Timesheet", ts, "custom_delivery_note") for ts in timesheets]

	def test_one_draft_dn_per_sales_order_links_every_timesheet(self):
		# MIS-2026-0075: 2 h + 1 h + 1 h of timesheets, one Delivery Note per Sales Order in one go.
		mis, ts = self._make_mis([2, 1, 1])
		self._deliver(mis, "_T-DN-1", 2)
		self._deliver(mis, "_T-DN-2", 1)
		self._deliver(mis, "_T-DN-3", 1)
		self.assertEqual(self._linked_dns(ts), ["_T-DN-1", "_T-DN-2", "_T-DN-3"])

	def test_each_dn_gets_timesheets_matching_its_hours(self):
		# MIS-2026-0001: Delivery Notes of 1 h, 2 h, 1 h over timesheets of 2 h, 1 h, 1 h.
		mis, ts = self._make_mis([2, 1, 1])
		self._deliver(mis, "_T-DN-1", 1)
		self._deliver(mis, "_T-DN-2", 2)
		self._deliver(mis, "_T-DN-3", 1)
		self.assertEqual(self._linked_dns(ts), ["_T-DN-2", "_T-DN-1", "_T-DN-3"])

	def test_second_dn_while_first_is_draft_links_remaining_timesheet(self):
		# MIS-2026-0074: 2 h delivered and left in Draft, then the remaining 0.5 h.
		mis, ts = self._make_mis([1, 1, 0.5])
		self._deliver(mis, "_T-DN-1", 2)
		self._deliver(mis, "_T-DN-2", 0.5)
		self.assertEqual(self._linked_dns(ts), ["_T-DN-1", "_T-DN-1", "_T-DN-2"])

	def test_second_dn_after_first_is_submitted_links_remaining_timesheet(self):
		mis, ts = self._make_mis([1, 1, 0.5])
		self._deliver(mis, "_T-DN-1", 2, docstatus=1)
		self._deliver(mis, "_T-DN-2", 0.5)
		self.assertEqual(self._linked_dns(ts), ["_T-DN-1", "_T-DN-1", "_T-DN-2"])

	def test_partial_delivery_leaves_undelivered_timesheet_unlinked(self):
		mis, ts = self._make_mis([1, 1, 0.5])
		self._deliver(mis, "_T-DN-1", 2)
		self.assertEqual(self._linked_dns(ts), ["_T-DN-1", "_T-DN-1", None])

	def test_timesheets_without_billable_hours_are_linked(self):
		# MIS-2026-0072 / MIS-October-0016: 0-billable timesheets stayed without a Delivery Note.
		mis, ts = self._make_mis([1, 1, 0.5, 0, 0])
		self._deliver(mis, "_T-DN-1", 2.5)
		self.assertEqual(self._linked_dns(ts), ["_T-DN-1"] * 5)

	def test_timesheets_without_billable_hours_of_other_projects_are_linked(self):
		# A project with no billable hours never gets a Delivery Note of its own.
		mis, ts = self._make_mis([1, 0, 0.5], [PROJECT, "_T-MIS-PROJ-0H", "_T-MIS-PROJ-OTHER"])
		self._deliver(mis, "_T-DN-1", 1)
		self.assertEqual(self._linked_dns(ts), ["_T-DN-1", "_T-DN-1", None])

	def test_linked_timesheet_without_billable_hours_keeps_its_dn(self):
		mis, ts = self._make_mis([1, 1, 0])
		self._deliver(mis, "_T-DN-1", 1)
		self._deliver(mis, "_T-DN-2", 1)
		self.assertEqual(self._linked_dns(ts), ["_T-DN-1", "_T-DN-2", "_T-DN-1"])

	def test_timesheet_longer_than_dn_is_linked_to_first_dn(self):
		mis, ts = self._make_mis([4])
		self._deliver(mis, "_T-DN-1", 2)
		self._deliver(mis, "_T-DN-2", 2)
		self.assertEqual(self._linked_dns(ts), ["_T-DN-1"])


class TestMisTimesheetLineHours(FrappeTestCase):
	"""#2275: a Timesheet with several time logs shows each project's own hours, not the Timesheet total
	on every log. Records are written with db_insert (no validation); every test is rolled back."""

	IMPL = "_T-MIS-IMPL-2275"
	OTHER = "_T-MIS-PROJ-2275-OTHER"

	def tearDown(self):
		frappe.db.rollback()

	def _make_timesheet(self, name, logs):
		"""logs: (project, hours, billing_hours, is_billable). The Timesheet totals hold every log, as
		ERPNext sets them: total_billable_hours only counts billable logs."""
		ts = frappe.get_doc({
			"doctype": "Timesheet", "name": name, "employee": "_T-MIS-EMP-2275", "start_date": "2026-11-10",
			"total_hours": sum(log[1] for log in logs),
			"total_billable_hours": sum(log[2] for log in logs if log[3]),
		})
		ts.db_insert()
		for i, (project, hours, billing_hours, is_billable) in enumerate(logs, start=1):
			frappe.get_doc({
				"doctype": "Timesheet Detail", "name": f"{name}-{i}", "parent": name, "parenttype": "Timesheet",
				"parentfield": "time_logs", "idx": i, "project": project, "hours": hours,
				"billing_hours": billing_hours, "is_billable": is_billable,
			}).db_insert()

	def _mis_rows(self):
		frappe.get_doc({"doctype": "Employee", "name": "_T-MIS-EMP-2275", "employee_name": "T"}).db_insert()
		frappe.get_doc({"doctype": "Project", "name": PROJECT, "custom_implementation": self.IMPL}).db_insert()
		frappe.get_doc({"doctype": "Project", "name": self.OTHER}).db_insert()
		self._make_timesheet("_T-MIS-TS-2275-1", [
			(PROJECT, 1, 1, 1), (PROJECT, 2, 2, 1), (PROJECT, 0.5, 0.5, 0), (self.OTHER, 4, 4, 1),
		])
		self._make_timesheet("_T-MIS-TS-2275-2", [(PROJECT, 1.5, 1, 1)])
		mis = frappe.get_doc({
			"doctype": "Monthly Implementation Summary", "implementation": self.IMPL,
			"year": "2026", "month": "November",
		})
		mis.set_timesheets_table()
		return mis

	def test_multi_log_timesheet_is_one_row_with_its_projects_hours(self):
		mis = self._mis_rows()
		rows = {r.timesheet: (r.project, r.total_hours, r.billable_hours) for r in mis.timesheets_table}
		self.assertEqual(len(mis.timesheets_table), 2)
		self.assertEqual(rows["_T-MIS-TS-2275-1"], (PROJECT, 3.5, 3))
		self.assertEqual(rows["_T-MIS-TS-2275-2"], (PROJECT, 1.5, 1))

	def test_project_hours_add_up_to_the_timesheet_logs(self):
		mis = self._mis_rows()
		self.assertEqual([(r.project, r.billable_hours) for r in mis.project_hours], [(PROJECT, 4)])

	def test_timesheet_on_two_projects_of_the_implementation_gives_one_row_per_project(self):
		second = "_T-MIS-PROJ-2275-B"
		frappe.get_doc({"doctype": "Project", "name": second, "custom_implementation": self.IMPL}).db_insert()
		self._make_timesheet("_T-MIS-TS-2275-3", [(PROJECT, 1, 1, 1), (second, 2, 2, 1), (second, 0.5, 0.5, 1)])
		mis = self._mis_rows()
		rows = sorted(
			(r.project, r.total_hours, r.billable_hours)
			for r in mis.timesheets_table if r.timesheet == "_T-MIS-TS-2275-3"
		)
		self.assertEqual(rows, [(PROJECT, 1, 1), (second, 2.5, 2.5)])
		self.assertEqual(
			sorted((r.project, r.billable_hours) for r in mis.project_hours), [(PROJECT, 5), (second, 2.5)]
		)

	def test_billable_edit_of_one_project_row_keeps_the_other_projects_logs(self):
		from types import SimpleNamespace

		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_set_timesheet_billable_hours,
		)

		logs = [
			frappe._dict(project=PROJECT, hours=1, billing_hours=1),
			frappe._dict(project=PROJECT, hours=3, billing_hours=3),
			frappe._dict(project=self.OTHER, hours=2, billing_hours=2),
		]
		ts = SimpleNamespace(
			name="_T-MIS-TS-2275-EDIT", docstatus=0, time_logs=logs,
			get=lambda field: logs if field == "time_logs" else None,
			save=lambda **kw: None, reload=lambda: None,
		)
		with patch("frappe.db.set_value"):
			_set_timesheet_billable_hours(ts, 2, PROJECT)
		self.assertEqual([log.billing_hours for log in logs], [0.5, 1.5, 2])


class TestMisDnMultiLine(FrappeTestCase):
	"""#2290: Billable hours edits survive the Timesheet save, and a DN line may get more hours than it has open."""

	def tearDown(self):
		frappe.db.rollback()

	def _edit_billable(self, logs, target):
		"""Run the MIS edit, then save the way ERPNext does: Timesheet.update_billing_hours on every log."""
		from types import SimpleNamespace

		from erpnext.projects.doctype.timesheet.timesheet import Timesheet

		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_set_timesheet_billable_hours,
		)

		def save(**kw):
			for log in logs:
				Timesheet.update_billing_hours(None, log)

		ts = SimpleNamespace(
			name="_T-MIS-TS-2290", docstatus=0, time_logs=logs,
			get=lambda field: logs if field == "time_logs" else None,
			save=save, reload=lambda: None,
		)
		with patch("frappe.db.set_value"), patch("frappe.msgprint"):
			_set_timesheet_billable_hours(ts, target, PROJECT)
		return [(log.billing_hours, log.is_billable) for log in logs]

	def test_billable_set_to_zero_stays_zero(self):
		logs = [frappe._dict(idx=1, project=PROJECT, hours=2, billing_hours=2, is_billable=1)]
		self.assertEqual(self._edit_billable(logs, 0), [(0, 0)])

	def test_billable_hours_on_a_non_billable_log_are_kept(self):
		logs = [frappe._dict(idx=1, project=PROJECT, hours=2, billing_hours=0, is_billable=0)]
		self.assertEqual(self._edit_billable(logs, 1.5), [(1.5, 1)])

	def _logged_comment(self, before_total, before_rows, after_rows):
		from types import SimpleNamespace

		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_log_billable_change,
		)

		comments = []
		doc = SimpleNamespace(
			billable_hours=sum(h for _ts, _p, h in after_rows),
			timesheets_table=[frappe._dict(timesheet=ts, project=p, billable_hours=h) for ts, p, h in after_rows],
			add_comment=lambda kind, text: comments.append((kind, text)),
		)
		_log_billable_change(doc, before_total, before_rows)
		return comments

	def test_billable_change_shows_in_the_activity(self):
		comments = self._logged_comment(
			19, {("TS-1", PROJECT): 15, ("TS-2", PROJECT): 4}, [("TS-1", PROJECT, 3), ("TS-2", PROJECT, 4)]
		)
		self.assertEqual(len(comments), 1)
		kind, text = comments[0]
		self.assertEqual(kind, "Info")
		self.assertIn("changed Billable Hours from 19 to 7<br>", text)
		self.assertIn(f"TS-1 ({PROJECT}): 15 → 3", text)
		self.assertNotIn("TS-2", text)

	def test_no_activity_when_nothing_changed(self):
		self.assertEqual(self._logged_comment(4, {("TS-2", PROJECT): 4}, [("TS-2", PROJECT, 4)]), [])

	def _typed(self, typed, prev_billable, manual=0, from_timesheets=False, total_hours=19, timesheet_billable=7):
		"""What validate does with Billable Hours: read the typed value, recalculate from the timesheets
		(Total Hours `total_hours`, their billable `timesheet_billable`), put the typed value back."""
		mis = frappe.get_doc({"doctype": "Monthly Implementation Summary", "billable_hours": typed,
			"billable_hours_manual": manual})
		mis.flags.billable_from_timesheets = from_timesheets
		prev = frappe._dict(billable_hours=prev_billable)
		with patch.object(type(mis), "add_comment") as add_comment:
			kept = mis._typed_billable_hours(prev)
			mis.total_hours, mis.billable_hours = total_hours, timesheet_billable
			mis._apply_typed_billable_hours(prev, kept)
		return mis.billable_hours, mis.billable_hours_manual, [c.args for c in add_comment.call_args_list]

	def test_typed_billable_hours_are_kept_and_logged(self):
		self.assertEqual(self._typed(3, 7), (3, 1, [("Info", "changed Billable Hours from 7 to 3")]))

	def test_billable_hours_can_go_up_to_the_total_hours(self):
		self.assertEqual(self._typed(19, 7)[:2], (19, 1))

	def test_billable_hours_above_the_total_hours_are_refused(self):
		with self.assertRaises(frappe.ValidationError):
			self._typed(20, 7)

	def test_typed_billable_hours_stay_on_the_next_save(self):
		self.assertEqual(self._typed(3, 3, manual=1), (3, 1, []))

	def test_typed_billable_hours_go_down_with_the_total_hours(self):
		billable, manual, comments = self._typed(10, 10, manual=1, total_hours=8)
		self.assertEqual((billable, manual), (8, 1))
		self.assertEqual(comments, [("Info", "lowered Billable Hours from 10 to 8, the Total Hours on the timesheets")])

	def test_timesheet_approval_edit_goes_back_to_the_timesheets_total(self):
		self.assertEqual(self._typed(5, 3, manual=1, from_timesheets=True), (7, 0, []))

	def test_untyped_billable_hours_follow_the_timesheets(self):
		self.assertEqual(self._typed(7, 7), (7, 0, []))

	def test_recalculated_total_is_not_a_typed_value(self):
		# The form script sets Billable Hours to the Timesheets table's total when a row changes
		mis = frappe.get_doc({"doctype": "Monthly Implementation Summary", "billable_hours": 9,
			"billable_hours_manual": 1, "timesheets_table": [{"billable_hours": 4}, {"billable_hours": 5}]})
		self.assertIsNone(mis._typed_billable_hours(frappe._dict(billable_hours=3)))
		self.assertEqual(mis.billable_hours_manual, 0)

	def test_dn_hours_follow_the_typed_total(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_project_billable_hours,
		)

		rows = [frappe._dict(project="P1", billable_hours=6), frappe._dict(project="P2", billable_hours=2)]
		doc = frappe._dict(project_hours=rows, billable_hours=4, billable_hours_manual=1)
		self.assertEqual(_project_billable_hours(doc), {"P1": 3, "P2": 1})
		doc.billable_hours_manual = 0
		self.assertEqual(_project_billable_hours(doc), {"P1": 6, "P2": 2})

	def _allocate(self, items, open_qty, not_hours=()):
		from types import SimpleNamespace

		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_create_dns_for_allocations,
		)

		doc = SimpleNamespace(delivered_hours=0, _create_dn_for_so_hours=lambda so, its, *a, **kw: f"DN-{so}")
		so_items = [
			frappe._dict(name=d, qty=q, delivered_qty=0, counts_as_hours=d not in not_hours)
			for d, q in open_qty.items()
		]
		with (
			patch(f"{MOD}._eligible_so_allocation_rows", return_value=[frappe._dict(sales_order="_T-SO-1")]),
			patch(f"{MOD}._so_all_items", return_value=so_items),
		):
			return _create_dns_for_allocations(doc, [{"sales_order": "_T-SO-1", "items": items}], 10, PROJECT), doc

	def test_line_can_get_more_hours_than_it_has_open(self):
		# Suncycle: all 8 h on line 1 (2 h open), nothing on line 2 -> one DN
		created, doc = self._allocate([{"so_detail": "L1", "hours": 8}], {"L1": 2, "L2": 5})
		self.assertEqual(created, ["DN-_T-SO-1"])
		self.assertEqual(doc.delivered_hours, 8)

	def test_total_is_still_capped_by_the_remaining_billable_hours(self):
		with self.assertRaises(frappe.ValidationError):
			self._allocate([{"so_detail": "L1", "hours": 11}], {"L1": 2})

	def test_fully_delivered_line_can_get_hours(self):
		created, doc = self._allocate([{"so_detail": "L1", "hours": 1}], {"L1": 0})
		self.assertEqual((created, doc.delivered_hours), (["DN-_T-SO-1"], 1))

	def test_lines_not_in_hours_use_no_billable_hours(self):
		# 20 licences + 5 h against 10 remaining billable hours: only the 5 h count
		created, doc = self._allocate(
			[{"so_detail": "LIC", "hours": 20}, {"so_detail": "H", "hours": 5}], {"LIC": 1, "H": 5}, not_hours=("LIC",)
		)
		self.assertEqual((created, doc.delivered_hours), (["DN-_T-SO-1"], 5))

	def test_delivered_hours_leave_out_lines_not_in_hours(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_delivery_notes_of_mis,
		)

		for i, uom in enumerate(("Hour", "Nos"), start=1):
			frappe.get_doc({"doctype": "Sales Order Item", "name": f"_T-SOI-2290-{i}", "parent": "_T-SO-2290",
				"parenttype": "Sales Order", "parentfield": "items", "idx": i, "uom": uom}).db_insert()
		frappe.get_doc({"doctype": "Delivery Note", "name": "_T-DN-2290",
			"custom_monthly_implementation_summary": "_T-MIS-2290"}).db_insert()
		for i, (qty, uom) in enumerate(((3, "Hour"), (7, "Nos")), start=1):
			frappe.get_doc({"doctype": "Delivery Note Item", "name": f"_T-DNI-2290-{i}", "parent": "_T-DN-2290",
				"parenttype": "Delivery Note", "parentfield": "items", "idx": i, "qty": qty, "uom": uom,
				"stock_uom": uom, "against_sales_order": "_T-SO-2290",
				"custom_against_monthly_implementation_summary": "_T-MIS-2290"}).db_insert()
		with patch(f"{MOD}._get_hour_uom", return_value="Hour"):
			self.assertEqual([d.hours for d in _delivery_notes_of_mis("_T-MIS-2290")], [3])

	def test_delivered_hours_of_a_one_line_sales_order_in_another_unit(self):
		# A one-line Sales Order's line is hours whatever its unit, as in _so_hour_items
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_delivery_notes_of_mis,
		)

		frappe.get_doc({"doctype": "Sales Order Item", "name": "_T-SOI-2290-ONE", "parent": "_T-SO-2290-ONE",
			"parenttype": "Sales Order", "parentfield": "items", "idx": 1, "uom": "Nos"}).db_insert()
		frappe.get_doc({"doctype": "Delivery Note", "name": "_T-DN-2290-ONE",
			"custom_monthly_implementation_summary": "_T-MIS-2290"}).db_insert()
		frappe.get_doc({"doctype": "Delivery Note Item", "name": "_T-DNI-2290-ONE", "parent": "_T-DN-2290-ONE",
			"parenttype": "Delivery Note", "parentfield": "items", "idx": 1, "qty": 4, "uom": "Nos",
			"stock_uom": "Nos", "against_sales_order": "_T-SO-2290-ONE",
			"custom_against_monthly_implementation_summary": "_T-MIS-2290"}).db_insert()
		with patch(f"{MOD}._get_hour_uom", return_value="Hour"):
			self.assertEqual([d.hours for d in _delivery_notes_of_mis("_T-MIS-2290")], [4])

	def test_line_of_another_sales_order_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			self._allocate([{"so_detail": "OTHER", "hours": 1}], {"L1": 2})

	def test_dialog_shows_every_sales_order_line(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_build_dn_allocation_rows,
		)

		lines = [
			frappe._dict(name="DONE", item_code="H", item_name="H", qty=2, delivered_qty=2, uom="Hour"),
			frappe._dict(name="OPEN", item_code="H", item_name="H", qty=5, delivered_qty=1, uom="Hour"),
			frappe._dict(name="LIC", item_code="L", item_name="L", qty=1, delivered_qty=0, uom="Nos"),
			frappe._dict(name="OVER", item_code="H", item_name="H", qty=1, delivered_qty=3, uom="Hour"),
		]
		with (
			patch(f"{MOD}._eligible_so_allocation_rows", return_value=[frappe._dict(sales_order="_T-SO-1")]),
			patch("frappe.get_all", return_value=lines),
			patch(f"{MOD}._existing_draft_dn_hours", return_value={}),
			patch(f"{MOD}._get_hour_uom", return_value="Hour"),
		):
			rows = _build_dn_allocation_rows(frappe._dict(), 10, project=PROJECT)
		got = [(i["so_detail"], i["remaining_qty"], i["allocated_hours"], i["counts_as_hours"])
			for i in rows[0]["items"]]
		# delivered and non-hour lines are shown with 0 pre-filled; only the open hour line gets hours
		self.assertEqual(got, [("DONE", 0, 0, 1), ("OPEN", 4, 4, 1), ("LIC", 1, 0, 0), ("OVER", 0, 0, 1)])

	def test_fully_delivered_line_is_put_on_the_dn(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_add_unmapped_so_lines,
		)

		so = frappe.get_doc({"doctype": "Sales Order", "name": "_T-SO-1", "items": [
			{"name": "DONE", "item_code": "H", "qty": 2, "delivered_qty": 2, "rate": 100},
			{"name": "OPEN", "item_code": "H", "qty": 5, "delivered_qty": 1, "rate": 100},
		]})
		dn = frappe.new_doc("Delivery Note")
		dn.append("items", {"so_detail": "OPEN", "item_code": "H"})  # what ERPNext mapped
		with patch("frappe.get_doc", return_value=so), patch.object(type(dn), "run_method"):
			_add_unmapped_so_lines(dn, "_T-SO-1", {"DONE": 3, "OPEN": 1})
		self.assertEqual([i.so_detail for i in dn.items], ["DONE", "OPEN"])  # Sales Order line order
		self.assertEqual((dn.items[0].against_sales_order, dn.items[0].rate), ("_T-SO-1", 100))


class TestDeliveryNoteMonthlyImplementationSummary(FrappeTestCase):
	"""The Delivery Note shows its MIS in the "phamos" section at the top of the form."""

	def setUp(self):
		# The MIS Delivery Note table is gone after #1987; the patch still reads it on old sites.
		_legacy_table("MIS Delivery Note", "delivery_note")

	def tearDown(self):
		frappe.db.rollback()
		_drop_legacy_tables()

	def test_dn_created_from_mis_links_the_mis(self):
		mis = frappe.get_doc({"doctype": "Monthly Implementation Summary", "name": "_T-MIS-1"})
		dn = frappe.new_doc("Delivery Note")
		dn.append("items", {"so_detail": "_T-SOI-1"})
		mod = "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary"
		with (
			patch("erpnext.selling.doctype.sales_order.sales_order.make_delivery_note", return_value=dn),
			patch.object(type(dn), "insert"),
			patch.object(type(dn), "run_method"),
			patch(f"{mod}._mirror_dn_items_into_mis"),
			patch(f"{mod}._so_all_items", return_value=[]),
			patch("frappe.db.get_value", return_value="_T-PROJ"),
		):
			mis._create_dn_for_so_hours("_T-SO-1", [{"so_detail": "_T-SOI-1", "hours": 2}], "_T-PROJ",
				skip_default_stamp=True)
		self.assertEqual(dn.custom_monthly_implementation_summary, "_T-MIS-1")

	def test_patch_fills_mis_on_existing_dns(self):
		from phamos.patches.v1_0.set_delivery_note_monthly_implementation_summary import execute

		for name in ("_T-MIS-A", "_T-MIS-B"):
			frappe.get_doc({"doctype": "Monthly Implementation Summary", "name": name}).db_insert()
		for name in ("_T-DN-ITEM", "_T-DN-ROW", "_T-DN-NONE"):
			frappe.get_doc({"doctype": "Delivery Note", "name": name}).db_insert()
		frappe.get_doc({
			"doctype": "Delivery Note Item", "name": "_T-DNI-1", "parent": "_T-DN-ITEM",
			"parenttype": "Delivery Note", "parentfield": "items",
			"custom_against_monthly_implementation_summary": "_T-MIS-A",
		}).db_insert()
		frappe.db.sql("insert into `tabMIS Delivery Note` (name, parent, idx, delivery_note) values "
			"('_T-MDN-1', '_T-MIS-B', 1, '_T-DN-ROW')")

		with patch("frappe.db.table_exists", return_value=True):
			execute()

		got = {n: frappe.db.get_value("Delivery Note", n, "custom_monthly_implementation_summary")
			for n in ("_T-DN-ITEM", "_T-DN-ROW", "_T-DN-NONE")}
		self.assertEqual(got, {"_T-DN-ITEM": "_T-MIS-A", "_T-DN-ROW": "_T-MIS-B", "_T-DN-NONE": None})

	def test_patch_without_the_old_table_fills_from_lines(self):
		from phamos.patches.v1_0.set_delivery_note_monthly_implementation_summary import execute

		frappe.get_doc({"doctype": "Monthly Implementation Summary", "name": "_T-MIS-A"}).db_insert()
		for name in ("_T-DN-ITEM", "_T-DN-SET"):
			frappe.get_doc({"doctype": "Delivery Note", "name": name}).db_insert()
		frappe.db.set_value("Delivery Note", "_T-DN-SET", "custom_monthly_implementation_summary", "_T-MIS-X")
		for dn in ("_T-DN-ITEM", "_T-DN-SET"):
			frappe.get_doc({
				"doctype": "Delivery Note Item", "name": f"{dn}-1", "parent": dn,
				"parenttype": "Delivery Note", "parentfield": "items",
				"custom_against_monthly_implementation_summary": "_T-MIS-A",
			}).db_insert()

		with patch("frappe.db.table_exists", return_value=False):
			execute()

		got = {n: frappe.db.get_value("Delivery Note", n, "custom_monthly_implementation_summary")
			for n in ("_T-DN-ITEM", "_T-DN-SET")}
		self.assertEqual(got, {"_T-DN-ITEM": "_T-MIS-A", "_T-DN-SET": "_T-MIS-X"})

	def test_mis_fields_sit_in_implementation_specific_sections(self):
		dn = [(f.fieldname, f.label) for f in frappe.get_meta("Delivery Note").fields[:3]]
		self.assertEqual(dn, [
			("custom_phamos", "Implementation Specific"),
			("custom_implementation", "Implementation"),
			("custom_monthly_implementation_summary", "Monthly Implementation Summary"),
		])
		item = [f.fieldname for f in frappe.get_meta("Delivery Note Item").fields[:4]]
		self.assertEqual(item, [
			"custom_implementation_specific",
			"custom_against_monthly_implementation_summary",
			"custom_ref_doc",
			"custom_implementation_specific_end",
		])


class TestMisOneWayLinks(FrappeTestCase):
	"""#1987: Delivery Notes and Sales Invoices point at their MIS; the MIS keeps no link to them, so a
	submitted MIS doesn't block cancelling them."""

	def tearDown(self):
		frappe.db.rollback()
		_drop_legacy_tables()

	def _mis(self, name="_T-MIS-1", docstatus=1, billable_hours=20, creation=None):
		mis = frappe.get_doc({
			"doctype": "Monthly Implementation Summary", "name": name, "docstatus": docstatus,
			"billable_hours": billable_hours, "status": "Open" if docstatus == 1 else "Draft",
		})
		if creation:
			mis.creation = creation
		mis.db_insert()
		return mis

	def _dn(self, name, mis, hours, status="To Bill", docstatus=1, own_lines=True, uom="Hour"):
		frappe.get_doc({
			"doctype": "Delivery Note", "name": name, "docstatus": docstatus, "status": status,
			"project": PROJECT, "grand_total": hours * 100, "custom_monthly_implementation_summary": mis,
		}).db_insert()
		frappe.get_doc({
			"doctype": "Delivery Note Item", "name": f"{name}-1", "parent": name, "parenttype": "Delivery Note",
			"parentfield": "items", "idx": 1, "qty": hours, "uom": uom, "stock_uom": uom,
			"against_sales_order": "_T-SO-1",
			"custom_against_monthly_implementation_summary": mis if own_lines else None,
		}).db_insert()

	def test_mis_has_no_link_to_delivery_notes_or_sales_invoices(self):
		import json
		import os

		from frappe.modules import scrub

		def fields(doctype):
			"""From the app's JSON (the site may not be migrated yet). The ERPNext child table
			`delivery_note_item` is skipped: _mirror_dn_items_into_mis fills none of its links."""
			path = frappe.get_app_path("phamos", "phamos", "doctype", scrub(doctype), f"{scrub(doctype)}.json")
			if not os.path.exists(path):
				return []
			with open(path) as f:
				return json.load(f)["fields"]

		found = []
		for df in fields("Monthly Implementation Summary"):
			child = [] if df["fieldtype"] not in ("Table", "Table MultiSelect") else fields(df["options"])
			for f in [df, *child]:
				if f["fieldtype"] in ("Link", "Dynamic Link") and f.get("options") in ("Delivery Note", "Sales Invoice"):
					found.append((df["fieldname"], f["fieldname"]))
		self.assertEqual(found, [])

	def test_cancelling_a_dn_of_a_submitted_mis_is_not_blocked(self):
		from frappe.model.delete_doc import get_linked_docs

		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			clear_timesheet_stamps_on_delivery_note_cancel,
		)

		mis = self._mis()
		self._dn("_T-DN-1", mis.name, 2)
		frappe.get_doc({
			"doctype": "Timesheet", "name": "_T-MIS-TS-1", "docstatus": 1, "custom_delivery_note": "_T-DN-1",
		}).db_insert()
		frappe.get_doc({
			"doctype": "Timesheets", "name": "_T-MIS-TSROW-1", "parent": mis.name, "docstatus": 1,
			"parenttype": "Monthly Implementation Summary", "parentfield": "timesheets_table",
			"timesheet": "_T-MIS-TS-1", "delivery_note": "_T-DN-1",
		}).db_insert()
		dn = frappe.get_doc("Delivery Note", "_T-DN-1")

		clear_timesheet_stamps_on_delivery_note_cancel(dn)

		self.assertEqual(get_linked_docs(dn, "Cancel"), [])
		self.assertIsNone(frappe.db.get_value("Timesheet", "_T-MIS-TS-1", "custom_delivery_note"))
		self.assertIsNone(frappe.db.get_value("Timesheets", "_T-MIS-TSROW-1", "delivery_note"))

	def test_amended_dn_gets_the_timesheets_back(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_restamp_amended_delivery_note,
		)

		mis = self._mis()
		for i, hours in enumerate((1, 1), start=1):
			frappe.get_doc({"doctype": "Timesheet", "name": f"_T-MIS-TS-{i}", "docstatus": 1}).db_insert()
			frappe.get_doc({
				"doctype": "Timesheets", "name": f"_T-MIS-TSROW-{i}", "parent": mis.name, "docstatus": 1, "idx": i,
				"parenttype": "Monthly Implementation Summary", "parentfield": "timesheets_table",
				"timesheet": f"_T-MIS-TS-{i}", "project": PROJECT, "billable_hours": hours,
			}).db_insert()
		self._dn("_T-DN-1", mis.name, 2, status="Cancelled", docstatus=2)  # its stamps were cleared on cancel
		self._dn("_T-DN-1-1", mis.name, 2)
		frappe.db.set_value("Delivery Note", "_T-DN-1-1", "amended_from", "_T-DN-1")
		mis.reload()

		with patch(f"{MOD}._get_hour_uom", return_value="Hour"):
			_restamp_amended_delivery_note(mis, frappe.get_doc("Delivery Note", "_T-DN-1-1"))
			# a DN that is not an amendment is left to _create_dn_for_so_hours
			_restamp_amended_delivery_note(mis, frappe.get_doc("Delivery Note", "_T-DN-1"))

		self.assertEqual(
			[frappe.db.get_value("Timesheet", f"_T-MIS-TS-{i}", "custom_delivery_note") for i in (1, 2)],
			["_T-DN-1-1", "_T-DN-1-1"],
		)

	def test_overview_and_delivered_hours_come_from_the_dns_pointing_at_the_mis(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			get_deliveries_overview,
		)

		mis = self._mis()
		self._mis("_T-MIS-OTHER")
		self._dn("_T-DN-BILL", mis.name, 12)
		self._dn("_T-DN-DONE", mis.name, 8, status="Completed")
		self._dn("_T-DN-CANC", mis.name, 5, status="Cancelled", docstatus=2)
		self._dn("_T-DN-DRAFT", mis.name, 3, status="Draft", docstatus=0)
		self._dn("_T-DN-OLD", mis.name, 4, status="Completed", own_lines=False)  # header link only
		self._dn("_T-DN-OTHER", "_T-MIS-OTHER", 7)
		frappe.get_doc({
			"doctype": "Sales Invoice", "name": "_T-SI-1", "docstatus": 1, "status": "Paid",
		}).db_insert()
		frappe.get_doc({
			"doctype": "Sales Invoice Item", "name": "_T-SII-1", "parent": "_T-SI-1", "parenttype": "Sales Invoice",
			"parentfield": "items", "delivery_note": "_T-DN-DONE",
		}).db_insert()

		with patch(f"{MOD}._get_hour_uom", return_value="Hour"):
			data = get_deliveries_overview(mis.name)
			mis.reload()
			mis._recalculate_delivered_hours()

		rows = {r["delivery_note"]: r for r in data["rows"]}
		self.assertEqual(set(rows), {"_T-DN-BILL", "_T-DN-DONE", "_T-DN-CANC", "_T-DN-DRAFT", "_T-DN-OLD"})
		self.assertEqual({n: r["hours"] for n, r in rows.items()},
			{"_T-DN-BILL": 12, "_T-DN-DONE": 8, "_T-DN-CANC": 5, "_T-DN-DRAFT": 3, "_T-DN-OLD": 4})
		self.assertEqual(rows["_T-DN-DONE"]["sales_invoices"],
			[{"sales_invoice": "_T-SI-1", "status": "Paid", "docstatus": 1}])
		self.assertEqual(rows["_T-DN-BILL"]["sales_order"], "_T-SO-1")
		self.assertEqual(data["delivered_hours"], 24)  # not the cancelled one, not the draft
		self.assertEqual(data["not_invoiced_hours"], 12)
		self.assertEqual(mis.delivered_hours, 24)

	def test_sales_invoice_created_from_the_mis_points_at_it(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			create_sales_invoice_from_mis,
		)

		mis = self._mis()
		self._dn("_T-DN-1", mis.name, 2)
		si = frappe.new_doc("Sales Invoice")
		si.append("items", {"delivery_note": "_T-DN-1"})
		with (
			patch("erpnext.stock.doctype.delivery_note.delivery_note.make_sales_invoice", return_value=si),
			patch.object(type(si), "insert"),
			patch(f"{MOD}._find_existing_sales_invoice_for_delivery_note", return_value=None),
		):
			create_sales_invoice_from_mis(mis.name, "_T-DN-1")
		self.assertEqual(si.custom_monthly_implementation_summary, mis.name)

	def test_patch_fills_sales_invoices_from_the_old_rows(self):
		_legacy_table("MIS Sales Invoice", "sales_invoice")
		from phamos.patches.v1_0.mis_links_from_documents import _fill

		self._mis("_T-MIS-A", creation="2026-09-01 00:00:00")
		self._mis("_T-MIS-B", creation="2026-10-01 00:00:00")
		self._mis("_T-MIS-C", docstatus=2, creation="2026-08-01 00:00:00")
		for name in ("_T-SI-BOTH", "_T-SI-SET", "_T-SI-CANC", "_T-SI-NONE"):
			frappe.get_doc({"doctype": "Sales Invoice", "name": name}).db_insert()
		frappe.db.set_value("Sales Invoice", "_T-SI-SET", "custom_monthly_implementation_summary", "_T-MIS-X")
		for i, (parent, si) in enumerate([
			("_T-MIS-B", "_T-SI-BOTH"), ("_T-MIS-A", "_T-SI-BOTH"), ("_T-MIS-A", "_T-SI-SET"),
			("_T-MIS-C", "_T-SI-CANC"), ("_T-MIS-A", "_T-SI-GONE"),
		]):
			frappe.db.sql("insert into `tabMIS Sales Invoice` (name, parent, idx, sales_invoice) values (%s, %s, %s, %s)",
				(f"_T-MSI-{i}", parent, i, si))

		_fill("Sales Invoice", "MIS Sales Invoice", "sales_invoice")

		got = {n: frappe.db.get_value("Sales Invoice", n, "custom_monthly_implementation_summary")
			for n in ("_T-SI-BOTH", "_T-SI-SET", "_T-SI-CANC", "_T-SI-NONE")}
		self.assertEqual(got, {"_T-SI-BOTH": "_T-MIS-A", "_T-SI-SET": "_T-MIS-X", "_T-SI-CANC": None, "_T-SI-NONE": None})


class TestSalesOrderHoursAlert(FrappeTestCase):
	"""Sales Order hours banner on the MIS (#1484)."""

	def tearDown(self):
		frappe.db.rollback()

	def runway(self, total, delivered, so_date, today="2026-11-20"):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			so_hours_runway,
		)

		return so_hours_runway(total, delivered, so_date, today)

	def test_runway_from_average_since_so_date(self):
		# 142 days = ~4.66 months since the SO; 40 h delivered -> ~8.57 h/month; 160 h left -> ~19 months
		r = self.runway(200, 40, "2026-07-01")
		self.assertEqual(r["remaining_hours"], 160)
		self.assertAlmostEqual(r["monthly_rate"], 8.57, delta=0.02)
		self.assertGreater(r["runway_days"], 500)
		self.assertEqual(r["level"], "orange")

	def test_red_when_runway_is_four_weeks_or_less(self):
		# 100 h in 2 months -> 50 h/month; 15 h left -> ~9 days
		r = self.runway(115, 100, "2026-09-20")
		self.assertLessEqual(r["runway_days"], 28)
		self.assertEqual(r["level"], "red")

	def test_young_so_counts_as_one_month(self):
		# SO is 10 days old: rate = delivered / 1 month, not / 0.3 months
		r = self.runway(100, 20, "2026-11-10")
		self.assertEqual(r["monthly_rate"], 20)
		self.assertEqual(r["level"], "orange")

	def test_no_deliveries_yet_has_no_runway(self):
		r = self.runway(200, 0, "2026-10-01")
		self.assertIsNone(r["runway_days"])
		self.assertEqual(r["level"], "orange")

	def test_used_up_is_red(self):
		r = self.runway(100, 100, "2026-10-01")
		self.assertTrue(r["used_up"])
		self.assertEqual(r["level"], "red")

	def _mis_with_so_rows(self, status="Open", docstatus=1):
		for so, date in (("_T-SO-A", "2026-07-01"), ("_T-SO-B", "2026-09-20"), ("_T-SO-DONE", "2026-01-01")):
			frappe.get_doc({"doctype": "Sales Order", "name": so, "transaction_date": date}).db_insert()
		mis = frappe.get_doc({
			"doctype": "Monthly Implementation Summary", "name": "_T-MIS-SOH",
			"docstatus": docstatus, "status": status,
		})
		mis.db_insert()
		for i, (so, st, tot, deliv) in enumerate([
			("_T-SO-A", "To Deliver and Bill", "200", "40"),
			("_T-SO-B", "To Deliver", "115", "100"),
			("_T-SO-DONE", "Completed", "50", "50"),
		], start=1):
			frappe.get_doc({
				"doctype": "Sales Order Status", "name": f"_T-SOS-{i}", "parent": mis.name,
				"parenttype": "Monthly Implementation Summary", "parentfield": "sales_order_status_information",
				"idx": i, "sales_order": so, "status": st, "total_hrs": tot, "delivered_total_hrs": deliv,
				"so_title": f"Title {i}",
			}).db_insert()
		return mis

	def test_api_lists_only_deliverable_sales_orders(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			get_so_hours_alert,
		)

		mis = self._mis_with_so_rows()
		with patch(f"{MOD}.getdate", side_effect=lambda d=None: frappe.utils.getdate(d or "2026-11-20")):
			rows = get_so_hours_alert(mis.name)["rows"]
		self.assertEqual([r["sales_order"] for r in rows], ["_T-SO-A", "_T-SO-B"])
		self.assertEqual([r["level"] for r in rows], ["orange", "red"])
		self.assertEqual(rows[0]["so_title"], "Title 1")

	def test_api_total_adds_up_the_deliverable_sales_orders(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			get_so_hours_alert,
		)

		mis = self._mis_with_so_rows()
		with patch(f"{MOD}.getdate", side_effect=lambda d=None: frappe.utils.getdate(d or "2026-11-20")):
			total = get_so_hours_alert(mis.name)["total"]
		# _T-SO-A 200/40 and _T-SO-B 115/100; the completed SO is left out
		self.assertEqual((total["total_hours"], total["delivered_hours"], total["remaining_hours"]), (315, 140, 175))
		# combined pace ~8.57 + ~49.9 h/month -> 175 h last about 3 months: orange
		self.assertAlmostEqual(total["monthly_rate"], 58.5, delta=0.2)
		self.assertEqual(total["level"], "orange")

	def test_total_is_red_when_the_combined_runway_is_four_weeks_or_less(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			so_hours_total,
		)

		rows = [self.runway(115, 100, "2026-09-20"), self.runway(20, 20, "2026-10-01")]
		total = so_hours_total(rows)
		self.assertEqual(total["remaining_hours"], 15)
		self.assertLessEqual(total["runway_days"], 28)
		self.assertEqual(total["level"], "red")

	def test_over_delivered_so_does_not_eat_the_other_sos_hours(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			so_hours_total,
		)

		open_so = self.runway(200, 40, "2026-07-01")
		over = self.runway(50, 70, "2026-09-01")  # 20 h over: remaining -20
		total = so_hours_total([open_so, over])
		self.assertEqual((total["total_hours"], total["delivered_hours"]), (250, 110))
		self.assertEqual(total["remaining_hours"], 160)  # not 140
		self.assertEqual(total["monthly_rate"], open_so["monthly_rate"])
		self.assertEqual(total["level"], "orange")

	def test_api_is_empty_on_a_closed_mis(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			get_so_hours_alert,
		)

		mis = self._mis_with_so_rows(status="Closed")
		self.assertEqual(get_so_hours_alert(mis.name), {"rows": [], "total": None})


# SO-00457 (ICRC / Amaris): one line per consultant, sold in days of 8 hours (#2412)
SO_00457 = [  # (rate per day, qty in days, delivered days)
	(800, 12, 5),
	(1400, 12, 6),
	(900, 6, 4.5),
	(900, 6, 0.5),
]


def _day_line(i, rate, qty, delivered, **kw):
	return frappe._dict(name=f"_T-SOI-2412-{i}", item_code="_T-DAY", item_name="Consulting", qty=qty,
		delivered_qty=delivered, rate=rate, uom="Arbeitstag", stock_uom="Hour", conversion_factor=8, **kw)


class TestMisHoursByUnit(FrappeTestCase):
	"""#2412: a Sales Order line's hours are its quantity times its hours per unit (ERPNext's
	conversion_factor when the stock unit is the hour), and a Delivery Note keeps the line's unit."""

	def tearDown(self):
		frappe.db.rollback()

	def _insert_so(self, name, lines, customer="_T-CUST-2412", implementation="_T-IMPL-2412"):
		frappe.get_doc({"doctype": "Sales Order", "name": name, "docstatus": 1, "customer": customer,
			"customer_name": "Amaris", "custom_implementation": implementation, "status": "To Deliver and Bill",
			"transaction_date": "2026-10-01"}).db_insert()
		for idx, line in enumerate(lines, start=1):
			frappe.get_doc({"doctype": "Sales Order Item", "parent": name, "parenttype": "Sales Order",
				"parentfield": "items", "idx": idx, **line}).db_insert()

	def test_day_line_counts_eight_hours_a_day(self):
		self._insert_so("_T-SO-2412", [_day_line(i, *l) for i, l in enumerate(SO_00457, start=1)])
		frappe.get_doc({"doctype": "Implementation", "name": "_T-IMPL-2412", "customer": "_T-CUST-2412"}).db_insert()
		mis = frappe.new_doc("Monthly Implementation Summary")
		mis.implementation = "_T-IMPL-2412"
		with patch(f"{MOD}._get_hour_uom", return_value="Hour"):
			mis._set_sales_order_status_information()
		row = mis.sales_order_status_information[0]
		# 36 days, 16 delivered, 20 open: 288 h, 128 h, 160 h
		self.assertEqual((row.total_hrs, row.delivered_total_hrs, row.remaining_hrs), ("288", "128", "160"))

	def test_hour_line_counts_its_quantity(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_so_hour_items,
		)

		lines = [
			frappe._dict(name="H", qty=10, uom="Hour", stock_uom="Hour", conversion_factor=1),
			frappe._dict(name="LIC", qty=3, uom="Nos", stock_uom="Nos", conversion_factor=1),
		]
		with patch("frappe.get_all", return_value=lines), patch(f"{MOD}._get_hour_uom", return_value="Hour"):
			items = _so_hour_items("_T-SO-H")
		self.assertEqual([(i.name, i.hours_factor) for i in items], [("H", 1)])

	def test_nos_line_counts_no_hours_and_a_one_line_sales_order_keeps_factor_1(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_so_all_items,
		)

		lic = frappe._dict(name="LIC", qty=3, uom="Nos", stock_uom="Nos", conversion_factor=1)
		day = _day_line(1, 800, 12, 0)
		with patch(f"{MOD}._get_hour_uom", return_value="Hour"):
			with patch("frappe.get_all", return_value=[lic, day]):
				two = _so_all_items("_T-SO-2")
			with patch("frappe.get_all", return_value=[frappe._dict(lic)]):
				one = _so_all_items("_T-SO-1")
		self.assertEqual([(i.hours_factor, i.counts_as_hours) for i in two], [(None, False), (8, True)])
		self.assertEqual([(i.hours_factor, i.counts_as_hours) for i in one], [(1, True)])

	def _dn_with_lines(self, name, lines, mis_lines=True):
		frappe.get_doc({"doctype": "Delivery Note", "name": name,
			"custom_monthly_implementation_summary": "_T-MIS-2412"}).db_insert()
		for idx, (qty, uom, stock_uom, cf, so) in enumerate(lines, start=1):
			frappe.get_doc({"doctype": "Delivery Note Item", "parent": name, "parenttype": "Delivery Note",
				"parentfield": "items", "idx": idx, "qty": qty, "uom": uom, "stock_uom": stock_uom,
				"conversion_factor": cf, "against_sales_order": so,
				"custom_against_monthly_implementation_summary": "_T-MIS-2412" if mis_lines else None,
			}).db_insert()

	def test_hand_made_day_dn_counts_days_times_eight(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_delivery_notes_of_mis,
		)

		# DN-00570: 1 + 3 + 2 + 0.5 days, made by hand (no line points at the MIS)
		self._dn_with_lines("_T-DN-2412", [(q, "Arbeitstag", "Hour", 8, "_T-SO-2412") for q in (1, 3, 2, 0.5)],
			mis_lines=False)
		with patch(f"{MOD}._get_hour_uom", return_value="Hour"):
			self.assertEqual([d.hours for d in _delivery_notes_of_mis("_T-MIS-2412")], [52])

	def test_mis_dn_counts_days_times_eight_and_no_hours_for_nos(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_delivery_notes_of_mis,
		)

		self._dn_with_lines("_T-DN-2412", [
			(1.55, "Arbeitstag", "Hour", 8, "_T-SO-2412"),
			(2, "Hour", "Hour", 1, "_T-SO-2412"),
			(5, "Nos", "Nos", 1, "_T-SO-2412"),
		])
		with patch(f"{MOD}._get_hour_uom", return_value="Hour"):
			self.assertEqual([d.hours for d in _delivery_notes_of_mis("_T-MIS-2412")], [14.4])

	def test_dn_from_hours_on_a_day_line_is_in_days(self):
		mis = frappe.get_doc({"doctype": "Monthly Implementation Summary", "name": "_T-MIS-2412"})
		dn = frappe.new_doc("Delivery Note")
		# what ERPNext maps from the Sales Order line
		dn.append("items", {"so_detail": "_T-SOI-2412-1", "item_code": "_T-DAY", "uom": "Arbeitstag",
			"stock_uom": "Hour", "conversion_factor": 8, "rate": 800})
		with (
			patch("erpnext.selling.doctype.sales_order.sales_order.make_delivery_note", return_value=dn),
			patch(f"{MOD}._so_all_items", return_value=[frappe._dict(name="_T-SOI-2412-1", hours_factor=8)]),
			patch.object(type(dn), "insert"),
			patch.object(type(dn), "run_method"),
			patch(f"{MOD}._mirror_dn_items_into_mis"),
			patch("frappe.db.get_value", return_value="_T-PROJ"),
		):
			mis._create_dn_for_so_hours("_T-SO-2412", [{"so_detail": "_T-SOI-2412-1", "hours": 12.4}], "_T-PROJ",
				skip_default_stamp=True)
		item = dn.items[0]
		dn.set_qty_as_per_stock_uom()
		self.assertEqual((item.qty, item.uom, item.rate), (1.55, "Arbeitstag", 800))
		self.assertEqual(item.stock_qty, 12.4)

	def test_dialog_prefills_hours_up_to_the_open_hours_of_a_day_line(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_build_dn_allocation_rows,
		)

		lines = [_day_line(i, *l) for i, l in enumerate(SO_00457, start=1)]
		with (
			patch(f"{MOD}._eligible_so_allocation_rows", return_value=[frappe._dict(sales_order="_T-SO-2412")]),
			patch("frappe.get_all", return_value=lines),
			patch(f"{MOD}._existing_draft_dn_hours", return_value={}),
			patch(f"{MOD}._get_hour_uom", return_value="Hour"),
		):
			rows = _build_dn_allocation_rows(frappe._dict(), 60, project=PROJECT)
		got = [(i["remaining_qty"], i["remaining_hours"], i["allocated_hours"]) for i in rows[0]["items"]]
		# open days stay in days; 60 h fill line 1 (56 h open) and 4 h of line 2
		self.assertEqual(got, [(7, 56, 56), (6, 48, 4), (1.5, 12, 0), (5.5, 44, 0)])
		self.assertEqual(rows[0]["so_remaining_hrs"], 160)


# SO-00457: who each line is for is only in its description (#2413)
SO_00457_PEOPLE = [  # (description, employee, employee name, November billable hours)
	("ERPNext Services from Abhishek", "_T-EMP-A", "Abhishek Balam", 12.38),
	("ERPNext Services from Raffael", "_T-EMP-R", "Raffael Meyer", 22.75),
	("ERPNext Services from Gunther Schmidt", "_T-EMP-G", "Gunther Schmidt", 11.70),
	("<p>ERPNext Services from <b>Wolfram Schmidt</b></p>", "_T-EMP-W", "Wolfram Schmidt", 4.49),
]


def _mis_with_people(people):
	"""An unsaved MIS with one timesheet row per (employee, employee name, hours) on PROJECT."""
	rows = [frappe._dict(project=PROJECT, employee=e, employee_name=n, billable_hours=h) for e, n, h in people]
	return frappe._dict(
		timesheets_table=rows,
		project_hours=[frappe._dict(project=PROJECT, billable_hours=sum(r.billable_hours for r in rows))],
	)


class TestMisHoursPerPerson(FrappeTestCase):
	"""#2413: the DN dialog pre-fills each person's billable hours on the Sales Order line whose
	description has their name, without any new field."""

	def _rows(self, mis, lines, pool):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_build_dn_allocation_rows,
		)

		with (
			patch(f"{MOD}._eligible_so_allocation_rows", return_value=[frappe._dict(sales_order="_T-SO-2413")]),
			patch("frappe.get_all", return_value=lines),
			patch(f"{MOD}._existing_draft_dn_hours", return_value={}),
			patch(f"{MOD}._get_hour_uom", return_value="Hour"),
		):
			return _build_dn_allocation_rows(mis, pool, project=PROJECT)

	def _so_00457(self, descriptions=None):
		descriptions = descriptions or [d for d, *_ in SO_00457_PEOPLE]
		return [_day_line(i, *l, description=d) for i, (l, d) in enumerate(zip(SO_00457, descriptions), start=1)]

	def test_each_persons_hours_go_to_the_line_with_their_name(self):
		mis = _mis_with_people([p[1:] for p in SO_00457_PEOPLE])
		rows = self._rows(mis, self._so_00457(), 51.32)
		got = [(i["employee_name"], i["allocated_hours"]) for i in rows[0]["items"]]
		self.assertEqual(got, [
			("Abhishek Balam", 12.38), ("Raffael Meyer", 22.75), ("Gunther Schmidt", 11.7), ("Wolfram Schmidt", 4.49),
		])

	def test_dialog_lists_hours_per_person_with_their_line(self):
		from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary import (
			_dn_allocation_people,
			_person_billable_hours,
		)

		mis = _mis_with_people([p[1:] for p in SO_00457_PEOPLE] + [("_T-EMP-X", "Max Muster", 2)])
		rows = self._rows(mis, self._so_00457(), 53.32)
		people = _dn_allocation_people(rows, _person_billable_hours(mis, PROJECT))
		self.assertEqual(
			[(p["employee_name"], p["hours"], p.get("so_detail")) for p in people],
			[("Abhishek Balam", 12.38, "_T-SOI-2412-1"), ("Raffael Meyer", 22.75, "_T-SOI-2412-2"),
				("Gunther Schmidt", 11.7, "_T-SOI-2412-3"), ("Wolfram Schmidt", 4.49, "_T-SOI-2412-4"),
				("Max Muster", 2, None)],
		)

	def test_a_shared_first_name_needs_the_full_name(self):
		lines = self._so_00457([
			"ERPNext Services from Wolfram", "ERPNext Services from Wolfram Schmidt", "Consulting", "Consulting",
		])
		mis = _mis_with_people([("_T-EMP-W", "Wolfram Schmidt", 5), ("_T-EMP-M", "Wolfram Meyer", 3)])
		rows = self._rows(mis, lines, 8)
		got = [(i["employee_name"], i["allocated_hours"]) for i in rows[0]["items"]]
		# line 2 has the full name; "Wolfram" alone on line 1 is no one's, so it gets the rest top to bottom
		self.assertEqual(got, [("", 3), ("Wolfram Schmidt", 5), ("", 0), ("", 0)])

	def test_a_name_matches_whole_words_only(self):
		lines = self._so_00457(["Services from Raffaela", "Services from Raffael", "Consulting", "Consulting"])
		mis = _mis_with_people([("_T-EMP-R", "Raffael Meyer", 4)])
		rows = self._rows(mis, lines, 4)
		self.assertEqual([i["employee"] for i in rows[0]["items"]], ["", "_T-EMP-R", "", ""])

	def test_a_person_without_a_line_goes_top_to_bottom_on_unmatched_lines(self):
		lines = self._so_00457([
			"ERPNext Services from Abhishek", "Consulting", "ERPNext Services from Gunther Schmidt", "Consulting",
		])
		mis = _mis_with_people([("_T-EMP-A", "Abhishek Balam", 10), ("_T-EMP-X", "Max Muster", 60)])
		rows = self._rows(mis, lines, 70)
		got = [(i["employee_name"], i["allocated_hours"]) for i in rows[0]["items"]]
		# Gunther has no hours on this MIS, so line 3 is no one's: Max's 60 h fill line 2 (48 h open), then line 3
		self.assertEqual(got, [("Abhishek Balam", 10), ("", 48), ("", 12), ("", 0)])

	def test_a_persons_hours_are_capped_at_their_lines_open_hours(self):
		mis = _mis_with_people([("_T-EMP-G", "Gunther Schmidt", 20)])
		rows = self._rows(mis, self._so_00457(), 20)
		got = [(i["employee_name"], i["allocated_hours"]) for i in rows[0]["items"]]
		# line 3 has 1.5 days (12 h) open; the other 8 h go top to bottom on the lines of no one
		self.assertEqual(got, [("", 8), ("", 0), ("Gunther Schmidt", 12), ("", 0)])

	def test_a_sales_order_without_names_fills_top_to_bottom_as_before(self):
		lines = self._so_00457(["Consulting"] * 4)
		mis = _mis_with_people([p[1:] for p in SO_00457_PEOPLE])
		rows = self._rows(mis, lines, 60)
		self.assertEqual([i["allocated_hours"] for i in rows[0]["items"]], [56, 4, 0, 0])

	def test_a_first_name_shared_with_someone_on_another_project_of_the_mis_does_not_match(self):
		lines = self._so_00457(["ERPNext Services from Wolfram", "Consulting", "Consulting", "Consulting"])
		mis = _mis_with_people([("_T-EMP-W", "Wolfram Schmidt", 5)])
		mis.timesheets_table.append(frappe._dict(project="_T-OTHER-PROJ", employee="_T-EMP-M",
			employee_name="Wolfram Meyer", billable_hours=3))
		rows = self._rows(mis, lines, 5)
		self.assertEqual([i["employee"] for i in rows[0]["items"]], ["", "", "", ""])

	def test_a_name_with_html_spaces_in_the_description_matches(self):
		lines = self._so_00457(["Consulting", "Consulting", "<p>from&nbsp;Gunther&nbsp;Schmidt</p>", "Consulting"])
		# a second Gunther on the MIS: only the full name, across the &nbsp;, can match
		mis = _mis_with_people([("_T-EMP-G", "Gunther Schmidt", 4), ("_T-EMP-H", "Gunther Meyer", 1)])
		rows = self._rows(mis, lines, 4)
		self.assertEqual([i["allocated_hours"] for i in rows[0]["items"]], [0, 0, 4, 0])
