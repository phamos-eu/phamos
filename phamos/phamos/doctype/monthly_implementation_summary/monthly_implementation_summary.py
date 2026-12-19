# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import cint, get_first_day, get_last_day, flt, getdate, add_to_date, date_diff
from frappe.query_builder import Case, DocType, Order
from frappe.query_builder.functions import Sum
from frappe.desk.form.assign_to import add
from frappe.desk.form.assign_to import add as add_assignment

from phamos.phamos.doctype.implementation.implementation import (
	get_financial_history as get_implementation_financial_history,
)

MONTH_NAME_TO_NUM = {
	"January": 1, "February": 2, "March": 3, "April": 4, "May": 5, "June": 6,
	"July": 7, "August": 8, "September": 9, "October": 10, "November": 11, "December": 12,
}
YEAR_MIN = 2000
YEAR_MAX = 2100


def _get_hour_uom():
	return frappe.db.get_single_value("Phamos Settings", "hour_uom") or "Hour"


def _so_hour_items(sales_order):
	if not sales_order:
		frappe.throw(frappe._("Sales Order is required."))
	items = frappe.get_all(
		"Sales Order Item",
		filters={"parent": sales_order},
		fields=["name", "item_code", "item_name", "description", "qty", "delivered_qty",
			"rate", "uom", "stock_uom", "conversion_factor"],
		order_by="idx asc",
	)
	if not items:
		frappe.throw(frappe._("Sales Order {0} has no items.").format(sales_order))
	hour_uom = _get_hour_uom()
	for i in items:
		i.hours_factor = _line_hours_factor(i, hour_uom, only_line=len(items) == 1)
	hour_items = [i for i in items if i.hours_factor]
	if hour_items:
		return hour_items
	frappe.msgprint(
		frappe._("Sales Order {0} has no items with UOM {1}; its hours are counted as 0.").format(
			sales_order, frappe.bold(hour_uom)
		),
		indicator="orange",
		alert=True,
	)
	return []


def _so_all_items(sales_order):
	"""Every line of the Sales Order, any unit, delivered or not (#2290): the DN dialog shows them all.
	`hours_factor`: hours per unit of the line (#2412, see _line_hours_factor); `counts_as_hours`: the
	line has one. Only those lines use up billable hours and count as delivered hours."""
	items = frappe.get_all(
		"Sales Order Item",
		filters={"parent": sales_order},
		fields=["name", "item_code", "item_name", "description", "qty", "delivered_qty", "uom", "stock_uom",
			"conversion_factor"],
		order_by="idx asc",
	)
	hour_uom = _get_hour_uom()
	for i in items:
		i.hours_factor = _line_hours_factor(i, hour_uom, only_line=len(items) == 1)
		i.counts_as_hours = bool(i.hours_factor)
	return items


def _line_hours_factor(line, hour_uom, only_line=False):
	"""How many hours one unit of a Sales Order or Delivery Note line is (#2412), from ERPNext's own
	unit conversion on the line: 1 in the hour unit; `conversion_factor` when the stock unit is the hour
	unit (8 for a day of 8 hours); None for a line that is no time (Nos, licences, travel). The only line
	of a one-line Sales Order counts its quantity as hours (factor 1), as before."""
	if (line.get("uom") or "").strip() == hour_uom:
		return 1.0
	if (line.get("stock_uom") or "").strip() == hour_uom:
		return flt(line.get("conversion_factor")) or 1.0
	return 1.0 if only_line else None


def _add_unmapped_so_lines(dn, sales_order, hours_by_detail):
	"""ERPNext's make_delivery_note leaves out a Sales Order line that is fully delivered (or already on
	a draft Delivery Note). The MIS may deliver more hours on any line (#2290): map those lines here,
	with the same field map as ERPNext, and keep the Sales Order's line order."""
	from frappe.model.mapper import map_child_doc

	mapped = {item.so_detail for item in dn.items}
	missing = [d for d in hours_by_detail if d not in mapped]
	if not missing:
		return
	so = frappe.get_doc("Sales Order", sales_order)
	table_map = {
		"doctype": "Delivery Note Item",
		"field_map": {"rate": "rate", "name": "so_detail", "parent": "against_sales_order"},
	}
	for line in so.items:
		if line.name in missing:
			map_child_doc(line, dn, table_map, so)
	order = {line.name: pos for pos, line in enumerate(so.items)}
	dn.items = sorted(dn.items, key=lambda item: order.get(item.so_detail, 0))
	for idx, item in enumerate(dn.items, start=1):
		item.idx = idx
	dn.run_method("set_missing_values")


def _get_month_date_range(year_str, month_name):
	if not year_str or not month_name:
		return None, None
	month_num = MONTH_NAME_TO_NUM.get(month_name)
	if not month_num:
		return None, None
	try:
		year_int = int(str(year_str).strip())
		first_day = get_first_day(f"{year_int}-{month_num:02d}-01")
		return first_day, get_last_day(first_day)
	except (ValueError, TypeError):
		return None, None


def _require_docname(docname):
	if not docname:
		raise frappe.ValidationError("docname is required")



def _so_row_qty_str(v):
	"""String for Sales Order Status Data fields — avoids 100 vs 100.0 after submit."""
	f = flt(v)
	return str(int(f)) if f == int(f) else ("%.6f" % f).rstrip("0").rstrip(".") or "0"


# The Delivery Note / Sales Invoice points at its MIS; the MIS keeps no link back (#1987).
# A link from the MIS to them made a submitted MIS block cancelling them.
MIS_LINK_FIELD = "custom_monthly_implementation_summary"
DN_LINE_MIS_FIELD = "custom_against_monthly_implementation_summary"


def _counts_as_delivered(dn):
	return (dn.status or "") not in ("Draft", "Cancelled")


def _delivery_notes_of_mis(mis_name):
	"""The Delivery Notes that point at this MIS (header field, or a line the MIS created), any
	docstatus, oldest first. Hours: the lines the MIS created; without such lines, the lines in time
	units. A line's hours are its qty times its hours per unit (#2412: a day line counts 8 hours a day)."""
	if not mis_name:
		return []
	names = set(frappe.get_all("Delivery Note", filters={MIS_LINK_FIELD: mis_name}, pluck="name"))
	names.update(frappe.get_all(
		"Delivery Note Item",
		filters={"parenttype": "Delivery Note", DN_LINE_MIS_FIELD: mis_name},
		pluck="parent",
		distinct=True,
	))
	if not names:
		return []
	names = list(names)
	lines_by_dn = {}
	for line in frappe.get_all(
		"Delivery Note Item",
		filters={"parenttype": "Delivery Note", "parent": ["in", names]},
		fields=["parent", "qty", "uom", "stock_uom", "conversion_factor", "against_sales_order",
			DN_LINE_MIS_FIELD],
		order_by="idx asc",
	):
		lines_by_dn.setdefault(line.parent, []).append(line)
	hour_uom = _get_hour_uom()
	sos = {l.against_sales_order for ls in lines_by_dn.values() for l in ls if l.against_sales_order}
	one_line_so = {
		r.parent: True
		for r in frappe.get_all(
			"Sales Order Item", filters={"parent": ["in", list(sos)]},
			fields=["parent", "count(name) as n"], group_by="parent",
		)
		if cint(r.n) == 1
	} if sos else {}
	out = []
	for dn in frappe.get_all(
		"Delivery Note",
		filters={"name": ["in", names]},
		fields=["name", "docstatus", "status", "grand_total", "posting_date", "project"],
		order_by="posting_date asc, creation asc",
	):
		lines = lines_by_dn.get(dn.name, [])
		mis_lines = [l for l in lines if l.get(DN_LINE_MIS_FIELD) == mis_name]
		# The MIS's own lines in time units (#2290: a DN can also hold lines in other units, they are no
		# hours), or the only line of a one-line Sales Order. Without such lines, every line in time units.
		hours = sum(
			flt(l.qty) * (_line_hours_factor(
				l, hour_uom, only_line=bool(mis_lines and one_line_so.get(l.against_sales_order))
			) or 0)
			for l in (mis_lines or lines)
		)
		out.append(frappe._dict(
			delivery_note=dn.name,
			docstatus=cint(dn.docstatus),
			status=dn.status or "",
			grand_total=flt(dn.grand_total),
			posting_date=dn.posting_date,
			project=dn.project or "",
			sales_order=next((l.against_sales_order for l in lines if l.against_sales_order), ""),
			hours=flt(hours, 2),
		))
	return out


def _sales_invoices_of_mis(mis_name, delivery_notes=None):
	"""The Sales Invoices that point at this MIS or bill one of its Delivery Notes, any docstatus,
	each with the Delivery Notes it bills (`delivery_notes`)."""
	if not mis_name:
		return []
	if delivery_notes is None:
		delivery_notes = _delivery_notes_of_mis(mis_name)
	names = set(frappe.get_all("Sales Invoice", filters={MIS_LINK_FIELD: mis_name}, pluck="name"))
	dns_by_si = {}
	dn_names = [d.delivery_note for d in delivery_notes]
	if dn_names:
		for row in frappe.get_all(
			"Sales Invoice Item",
			filters={"parenttype": "Sales Invoice", "delivery_note": ["in", dn_names]},
			fields=["parent", "delivery_note"],
			distinct=True,
		):
			names.add(row.parent)
			dns_by_si.setdefault(row.parent, set()).add(row.delivery_note)
	if not names:
		return []
	return [
		frappe._dict(
			sales_invoice=si.name,
			docstatus=cint(si.docstatus),
			status=si.status or "",
			grand_total=flt(si.grand_total),
			posting_date=si.posting_date,
			delivery_notes=sorted(dns_by_si.get(si.name, ())),
		)
		for si in frappe.get_all(
			"Sales Invoice",
			filters={"name": ["in", list(names)]},
			fields=["name", "docstatus", "status", "grand_total", "posting_date"],
			order_by="posting_date asc, creation asc",
		)
	]


class MonthlyImplementationSummary(Document):

	def on_update(self):
		if not self.implementation:
			return

		account_manager = frappe.db.get_value(
			"Implementation",
			self.implementation,
			"account_manager"
		)

		if not account_manager:
			return

		# Running-month MIS are saved on every timesheet change: keep the account manager's
		# assignment (open or already closed by them) instead of re-sending it each time.
		# The same for any MIS saved by a timesheet refresh (an old-way Draft MIS is refreshed
		# on each Timesheet submit / cancel). A user saving an old-way MIS still reassigns.
		keep_assignment = self.flags.get("timesheet_refresh") or _is_running_month_mis(
			self.creation, self.year, self.month
		)
		if keep_assignment and frappe.db.exists(
			"ToDo",
			{
				"reference_type": self.doctype,
				"reference_name": self.name,
				"allocated_to": account_manager,
				"status": ["!=", "Cancelled"],
			},
		):
			return

		# Remove existing assignments
		frappe.db.delete(
			"ToDo",
			{
				"reference_type": self.doctype,
				"reference_name": self.name,
				"status": ["!=", "Cancelled"],
			},
		)

		# Assign new account manager
		add_assignment({
			"assign_to": [account_manager],
			"doctype": self.doctype,
			"name": self.name,
		})
	def validate(self):
		prev = self.get_doc_before_save() if not self.is_new() else None
		if prev and self.docstatus == 0:
			period_changed = str(self.year or "").strip() != str(
				prev.year or ""
			).strip() or (self.month or "").strip() != (prev.month or "").strip()
			impl_changed = (self.implementation or "") != (prev.implementation or "")
			if period_changed or impl_changed:
				self.timesheets_table = []

		if cint(self.docstatus) == 0:
			self.status = "Draft"

		self.validate_year()
		self.validate_month()
		if self.implementation and self.year and self.month and not self.timesheets_table:
			self.set_timesheets_table()
		typed_billable = self._typed_billable_hours(prev)
		self._recalculate_totals_from_timesheets_table()
		self._apply_typed_billable_hours(prev, typed_billable)
		self._recalculate_delivered_hours()
		self._sync_month_year_from_timesheet_dates()
		self.validate_year()
		self.validate_month()
		self.validate_duplicate_record()
		self._recalculate_delivery_note_item_amounts()
		if not self.is_closed():
			self._set_sales_order_status_information()
			self.populate_financial_history_fields()

	def _apply_typed_billable_hours(self, prev, typed_billable):
		"""After the totals are recalculated from the timesheets: put a typed Billable Hours back,
		within Total Hours, and log the change in the Activity (#2290)."""
		if typed_billable is not None:
			if prev and abs(typed_billable - flt(prev.billable_hours, 2)) >= 0.005:
				self._check_typed_billable_hours(typed_billable)
				self.add_comment("Info", frappe._("changed Billable Hours from {0} to {1}").format(
					_hours_text(prev.billable_hours), _hours_text(typed_billable)))
			elif typed_billable > flt(self.total_hours, 2) + 0.005:
				# Timesheet hours went down since the value was typed: keep it within Total Hours
				self.add_comment("Info", frappe._(
					"lowered Billable Hours from {0} to {1}, the Total Hours on the timesheets"
				).format(_hours_text(typed_billable), _hours_text(self.total_hours)))
				typed_billable = flt(self.total_hours, 2)
			self.billable_hours = typed_billable

	def _typed_billable_hours(self, prev):
		"""Billable Hours typed on the MIS is kept on every save, instead of the timesheets' total (#2290).
		A Billable hours edit in Timesheet Approval (flag
		billable_from_timesheets) goes back to the timesheets' total."""
		if self.flags.billable_from_timesheets:
			self.billable_hours_manual = 0
			return None
		typed = flt(self.billable_hours, 2)
		if prev and abs(typed - flt(prev.billable_hours, 2)) >= 0.005:
			if self.timesheets_table and abs(
				typed - flt(sum(flt(r.billable_hours) for r in self.timesheets_table), 2)
			) < 0.005:
				# The new value is the timesheets' total: a recalculation (the form script on a Timesheets
				# row change, or server code), not a typed value. It keeps following the timesheets.
				self.billable_hours_manual = 0
				return None
			self.billable_hours_manual = 1
			return typed
		return typed if cint(self.billable_hours_manual) else None

	def _check_typed_billable_hours(self, typed):
		"""A typed Billable Hours can't be more than the hours on the timesheets (Total Hours) (#2290)."""
		if typed < 0:
			frappe.throw(frappe._("Billable Hours cannot be negative."))
		if typed > flt(self.total_hours, 2) + 0.005:
			frappe.throw(frappe._(
				"Billable Hours ({0}) cannot be more than the Total Hours on the timesheets ({1})."
			).format(_hours_text(typed), _hours_text(self.total_hours)))

	def is_closed(self):
		return cint(self.docstatus) == 1 and self.status == "Closed"

	def before_submit(self):
		self.status = "Open"
		self._auto_submit_draft_delivery_notes()
		self._recalculate_delivered_hours() 

	def _push_delivery_note_item_edits_to_draft_dns(self):
		by_dn = {}
		for row in self.delivery_note_item or []:
			if row.custom_ref_doc:
				by_dn.setdefault(row.custom_ref_doc, []).append(row)
		for dn_name, rows in by_dn.items():
			if cint(frappe.db.get_value("Delivery Note", dn_name, "docstatus") or -1) != 0:
				continue
			dn = frappe.get_doc("Delivery Note", dn_name)
			changed = False
			for row in rows:
				target = next((it for it in dn.items if it.item_code == row.item_code), None)
				if not target:
					continue
				for fn in ("item_code", "description", "qty", "rate", "amount"):
					v = getattr(row, fn)
					if getattr(target, fn) != v:
						setattr(target, fn, v)
						changed = True
			if changed:
				dn.save()

	def _auto_submit_draft_delivery_notes(self):
		self._push_delivery_note_item_edits_to_draft_dns()
		errors = []
		prev_submitting = frappe.flags.get("mis_submitting")
		frappe.flags.mis_submitting = self.name
		try:
			for dn in _delivery_notes_of_mis(self.name):
				if dn.docstatus != 0:
					continue
				dn_name = dn.delivery_note
				try:
					frappe.get_doc("Delivery Note", dn_name).submit()
				except Exception as e:
					errors.append(f"{frappe.bold(dn_name)}: {str(e)}")
		finally:
			frappe.flags.mis_submitting = prev_submitting
		if errors:
			frappe.throw(
				frappe._("Could not submit the following Delivery Note(s):<br>{0}").format(
					"<br>".join(errors)
				)
			)

	def set_open_status(self, closed):
		if cint(self.docstatus) != 1:
			frappe.throw(frappe._("Only a submitted Monthly Implementation Summary can be closed or re-opened."))
		action = "Closed" if closed else "Re-opened"
		self._set_status("Closed" if closed else "Open", frappe._("{0} by {1}").format(action, frappe.session.user))

	def _set_status(self, status, comment):
		if self.status == status:
			return
		self.status = status
		self.flags.ignore_permissions = True
		self.flags.ignore_validate_update_after_submit = True
		if status == "Closed":
			self.flags.ignore_links = True  # child rows may reference already-cancelled DN/SI
		self.save()
		self.add_comment("Info", comment)

	def auto_close_if_fulfilled(self):
		if cint(self.docstatus) != 1 or self.status != "Open":
			return False
		if flt(self.billable_hours) > 0 and flt(self.delivered_hours) >= flt(self.billable_hours) - 0.0001:
			self._set_status("Closed", frappe._("Auto-closed: all billable hours have been delivered."))
			return True
		rows = self.sales_order_status_information or []
		if any((r.status or "") not in ("Completed", "Closed") for r in rows):
			return False
		delivery_notes = _delivery_notes_of_mis(self.name)
		sales_orders = {dn.sales_order for dn in delivery_notes if dn.sales_order}
		if not sales_orders and not delivery_notes and rows:
			return False
		for so in sales_orders:
			if frappe.db.get_value("Sales Order", so, "status") not in ("Completed", "Closed"):
				return False
		for dn in delivery_notes:
			if dn.docstatus == 2:
				continue
			if dn.status not in ("Completed", "Closed"):
				return False
		self._set_status("Closed", frappe._("Auto-closed: all linked Sales Orders / Delivery Notes are fulfilled."))
		return True

	def _sync_snapshot(self):
		"""Fields sync_and_auto_close may touch — used to skip saving when nothing changed."""
		return (
			tuple(
				(r.sales_order, r.status, r.total_hrs, r.delivered_total_hrs, r.remaining_hrs)
				for r in (self.sales_order_status_information or [])
			),
			(flt(self.sales_order_qty), flt(self.dn_qty), flt(self.timesheet_hrs), flt(self.remaining_hrs), cint(self.open_so)),
			(flt(self.delivered_hours), flt(self.remaining_billable_hours)),
		)

	def sync_and_auto_close(self):
		if self.is_closed():
			return False
		before = self._sync_snapshot()
		if not self.is_closed():
			self._set_sales_order_status_information()
			self.populate_financial_history_fields()
			self._recalculate_delivered_hours()
		if self._sync_snapshot() != before:
			self.flags.ignore_permissions = True
			self.flags.ignore_validate_update_after_submit = True
			self.save()
		return self.auto_close_if_fulfilled()

	def _recalculate_delivery_note_item_amounts(self):
		for row in self.delivery_note_item or []:
			row.amount = flt(flt(row.qty) * flt(row.rate), row.precision("amount"))

	def populate_financial_history_fields(self):
		if not self.implementation:
			self._clear_financial_history_fields()
			return
		customer = frappe.db.get_value("Implementation", self.implementation, "customer")
		if not customer:
			self._clear_financial_history_fields()
			return
		d = get_implementation_financial_history(self.implementation, customer) or {}
		self.sales_order_qty = flt(d.get("sales_order_qty"), 2)
		self.dn_qty = flt(d.get("dn_qty"), 2)
		self.timesheet_hrs = flt(d.get("timesheet_hrs"), 2)
		self.remaining_hrs = flt(d.get("remaining_hrs"), 2)
		self.open_so = 1 if d.get("open_so") else 0

	def _clear_financial_history_fields(self):
		self.sales_order_qty = self.dn_qty = self.timesheet_hrs = self.remaining_hrs = 0
		self.open_so = 0

	def _recalculate_delivered_hours(self):
		delivery_notes = [] if self.is_new() else _delivery_notes_of_mis(self.name)
		self.delivered_hours = flt(
			sum(dn.hours for dn in delivery_notes if _counts_as_delivered(dn)),
			2,
		)
		self.remaining_billable_hours = flt(flt(self.billable_hours) - self.delivered_hours, 2)

	def _set_sales_order_status_information(self):
		def clear_table():
			for r in list(self.sales_order_status_information or []):
				self.remove(r)

		if not self.implementation:
			clear_table()
			return
		customer = frappe.db.get_value("Implementation", self.implementation, "customer")
		if not customer:
			clear_table()
			return

		so_filters = {
			"customer": customer,
			"custom_implementation": self.implementation,
			"docstatus": 1,
		}
		target = {}
		for o in frappe.get_all(
			"Sales Order",
			filters=so_filters,
			fields=["name", "status", "customer_name", "project"],
			order_by="transaction_date desc",
		):
			hour_items = _so_hour_items(o.name)
			# qty and delivered_qty are in the line's unit; times its hours per unit (#2412)
			tot = flt(sum(flt(i.qty) * i.hours_factor for i in hour_items), 2)
			deliv = flt(sum(flt(i.delivered_qty) * i.hours_factor for i in hour_items), 2)
			rem = flt(tot - deliv, 2)
			target[o.name] = {
				"sales_order": o.name,
				"so_title": o.customer_name or "",
				"total_hrs": _so_row_qty_str(tot),
				"status": o.status or "",
				"delivered_total_hrs": _so_row_qty_str(deliv),
				"remaining_hrs": _so_row_qty_str(rem),
				"project": o.project or "",
			}

		if cint(self.docstatus) == 1:
			seen = set()
			for row in list(self.sales_order_status_information or []):
				so = row.sales_order
				if so not in target:
					self.remove(row)
					continue
				t = target[so]
				seen.add(so)
				if (row.so_title or "") != (t["so_title"] or ""):
					row.so_title = t["so_title"]
				if (row.status or "") != (t["status"] or ""):
					row.status = t["status"]
				if (row.project or "") != (t["project"] or ""):
					row.project = t["project"]
				for fn in ("total_hrs", "delivered_total_hrs", "remaining_hrs"):
					if flt(getattr(row, fn)) != flt(t[fn]):
						setattr(row, fn, t[fn])
			for so, t in target.items():
				if so not in seen:
					self.append("sales_order_status_information", t)
			return

		self.sales_order_status_information = []
		for t in target.values():
			self.append("sales_order_status_information", t)

	def _create_dn_for_so_hours(self, sales_order, item_allocations, project, skip_default_stamp=False,
			counted_hours=None):
		if not item_allocations:
			frappe.throw(frappe._("No item hours given for Sales Order {0}.").format(sales_order))
		from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note

		hours_by_detail = {a["so_detail"]: flt(a["hours"]) for a in item_allocations}
		factors = {i.name: i.hours_factor for i in _so_all_items(sales_order)}
		dn = make_delivery_note(sales_order, kwargs={"filtered_children": list(hours_by_detail)})
		dn.items = [item for item in dn.items if item.so_detail in hours_by_detail]
		_add_unmapped_so_lines(dn, sales_order, hours_by_detail)
		if not dn.items:
			frappe.throw(frappe._("Could not map any items for Sales Order {0}.").format(sales_order))
		for item in dn.items:
			# The line keeps the Sales Order's unit and rate (#2412): hours become days on a day line.
			# A line that is no time gets the typed quantity as it is.
			factor = factors.get(item.so_detail)
			hours = hours_by_detail[item.so_detail]
			item.qty = flt(hours / factor, 3) if factor else hours
			item.allow_zero_valuation_rate = 1
			item.custom_against_monthly_implementation_summary = self.name
		if not frappe.db.get_value("Sales Order", sales_order, "project"):
			dn.project = project
		dn.custom_implementation = self.implementation
		dn.custom_monthly_implementation_summary = self.name
		dn.run_method("calculate_taxes_and_totals")
		dn.insert()
		# The hours on lines in hours only (#2290); a caller without that split counts every line
		total_hours = flt(sum(hours_by_detail.values()) if counted_hours is None else counted_hours)
		_mirror_dn_items_into_mis(self.name, dn.name)
		if not skip_default_stamp:
			self._stamp_timesheets_for_delivered_hours(dn.name, total_hours, project)
		return dn.name

	def _stamp_timesheets_for_delivered_hours(self, dn_name, hours, project):
		"""Stamp custom_delivery_note = `dn_name` on not yet stamped Timesheets of this MIS:
		- this project's billable ones, whole ones whose billable hours fit in the Delivery Note's `hours`,
		  in table order. If none fits (one is longer than the Delivery Note), the first one is stamped,
		  so it does not stay without a Delivery Note.
		- every one without billable hours, of any project: a project with no billable hours never gets
		  a Delivery Note of its own, and they add no hours."""
		if not dn_name or flt(hours) <= 0 or not self.timesheets_table:
			return
		unstamped = [
			r for r in self.timesheets_table
			if r.timesheet
			and frappe.db.exists("Timesheet", r.timesheet)
			and not frappe.db.get_value("Timesheet", r.timesheet, "custom_delivery_note")
		]
		billable = [r for r in unstamped if r.project == project and flt(r.billable_hours) > 0]
		remaining = flt(hours)
		stamp = []
		for row in billable:
			if flt(row.billable_hours) <= remaining + 0.0001:
				stamp.append(row)
				remaining -= flt(row.billable_hours)
		if not stamp:
			stamp = billable[:1]
		stamp += [r for r in unstamped if flt(r.billable_hours) <= 0]
		for row in stamp:
			frappe.db.set_value("Timesheet", row.timesheet, "custom_delivery_note", dn_name, update_modified=False)

	def _sync_timesheet_delivery_note_column(self):
		ts_names = [r.timesheet for r in (self.timesheets_table or []) if r.timesheet]
		if not ts_names:
			return
		dn_by_ts = dict(frappe.get_all(
			"Timesheet",
			filters={"name": ["in", ts_names]},
			fields=["name", "custom_delivery_note"],
			as_list=True,
		))
		for row in self.timesheets_table or []:
			if row.timesheet and row.delivery_note != dn_by_ts.get(row.timesheet):
				row.delivery_note = dn_by_ts.get(row.timesheet)

	def validate_year(self):
		if not self.year:
			return
		year_str = (self.year or "").strip()
		if not year_str:
			frappe.throw("Year cannot be empty.")
		if len(year_str) != 4 or not year_str.isdigit():
			frappe.throw(f"Invalid year format. Use a 4-digit year (e.g. 2024). Got: {frappe.bold(self.year)}")
		try:
			y = int(year_str)
		except ValueError:
			frappe.throw(f"Invalid year format. Use a 4-digit year (e.g. 2024). Got: {frappe.bold(self.year)}")
		if y < YEAR_MIN or y > YEAR_MAX:
			frappe.throw(f"Year must be between {YEAR_MIN} and {YEAR_MAX}. Got: {frappe.bold(self.year)}")

	def validate_month(self):
		if self.month and self.month not in MONTH_NAME_TO_NUM:
			frappe.throw(
				f"Invalid month. Choose one of: January, February, March, April, May, June, "
				f"July, August, September, October, November, December. Got: {frappe.bold(self.month)}"
			)

	def validate_duplicate_record(self):
		if not (self.implementation and self.year and self.month):
			return
		# Only draft/submitted block duplicates; cancelled MIS can be replaced by a new doc.
		existing = frappe.get_all(
			"Monthly Implementation Summary",
			filters={
				"implementation": self.implementation,
				"year": self.year,
				"month": self.month,
				"name": ["!=", self.name],
				"docstatus": ["in", [0, 1]],
			},
			fields=["name"],
			limit=1,
		)
		if not existing:
			return
		link = frappe.utils.get_link_to_form("Monthly Implementation Summary", existing[0].name)
		impl = frappe.utils.get_link_to_form("Implementation", self.implementation)
		frappe.throw(
			f"A Monthly Implementation Summary record {link} already exists for "
			f"Implementation {impl}, Year {self.year} and Month {self.month}."
		)

	def _recalculate_totals_from_timesheets_table(self):
		if not self.timesheets_table:
			return
		self.total_hours = flt(sum(flt(r.total_hours) for r in self.timesheets_table), precision=2)
		self.billable_hours = flt(sum(flt(r.billable_hours) for r in self.timesheets_table), precision=2)

	def _sync_month_year_from_timesheet_dates(self):
		"""Keep Year / Month aligned with the calendar month of timesheet rows."""
		if not self.timesheets_table:
			return
		dates = []
		for r in self.timesheets_table:
			d = getattr(r, "date", None)
			if d:
				try:
					dates.append(getdate(d))
				except Exception:
					continue
		if not dates:
			return
		d0 = min(dates)
		months = list(MONTH_NAME_TO_NUM.keys())
		self.month = months[d0.month - 1]
		self.year = str(d0.year)

	def set_project_hours_table(self):
		"""Group the fetched timesheet rows by project and store total billable hours per project."""
		totals = {}
		for row in (self.timesheets_table or []):
			if not row.project:
				continue
			totals[row.project] = flt(totals.get(row.project, 0)) + flt(row.billable_hours)

		titles = dict(
			frappe.get_all(
				"Project", filters={"name": ["in", list(totals.keys())]}, fields=["name", "project_name"], as_list=True
			)
		) if totals else {}

		self.project_hours = []
		for project, hours in sorted(totals.items()):
			self.append("project_hours", {
				"project": project,
				"project_title": titles.get(project, ""),
				"billable_hours": flt(hours),
			})

	def set_timesheets_table(self):
		if not self.year or not self.month:
			self.timesheets_table = []
			return
		from_date, to_date = _get_month_date_range(self.year, self.month)
		if not from_date or not to_date:
			self.timesheets_table = []
			return
		projects = frappe.get_all(
			"Project", filters={"custom_implementation": self.implementation}, pluck="name"
		)
		if not projects:
			self.timesheets_table = []
			return
		TS = DocType("Timesheet")
		TD = DocType("Timesheet Detail")
		Emp = DocType("Employee")
		# One row per Timesheet and project, with the hours of that project's time logs only (#2275):
		# the Timesheet's own totals counted every time log once per row and also held other projects' hours.
		line_hours = Sum(TD.hours)
		line_billable_hours = Sum(Case().when(TD.is_billable == 1, TD.billing_hours).else_(0))
		rows = (
			frappe.qb.from_(TS)
			.inner_join(TD).on(TD.parent == TS.name)
			.inner_join(Emp).on(Emp.name == TS.employee)
			.select(
				TS.name.as_("ts_name"),
				TS.start_date.as_("date"),
				line_hours.as_("total_hours"),
				line_billable_hours.as_("total_billable_hours"),
				TS.custom_rating.as_("rating"),
				TD.project.as_("project"),
				TS.employee,
				Emp.employee_name.as_("employee_name"),
				TS.note.as_("description"),
				TS.custom_delivery_note.as_("delivery_note"),
			)
			.where(TD.project.isin(projects))
			.where(TS.docstatus != 2)
			.where(TS.start_date.between(from_date, to_date))
			.groupby(TS.name, TD.project)
			.orderby(Emp.employee_name, order=Order.asc)
			.orderby(line_billable_hours, order=Order.desc)
		).run(as_dict=True)
		self.timesheets_table = []
		# A Timesheet being deleted is still in the database during its on_trash.
		exclude = self.flags.get("exclude_timesheets") or ()
		for row in rows:
			if row.ts_name in exclude:
				continue
			self.append(
				"timesheets_table",
				{
					"timesheet": row.ts_name or None,
					"date": row.date,
					"total_hours": flt(row.total_hours),
					"billable_hours": flt(row.total_billable_hours),
					"rating": row.rating or "",
					"project": row.project or None,
					"employee": row.employee or None,
					"employee_name": row.employee_name or "",
					"description": row.description or "",
					"delivery_note": row.delivery_note or None,
				},
			)

		self.set_project_hours_table()


def _delivered_hours_by_project(doc):
	totals = {}
	for dn in _delivery_notes_of_mis(doc.name):
		if dn.project and _counts_as_delivered(dn):
			totals[dn.project] = flt(totals.get(dn.project, 0)) + dn.hours
	return totals


def _eligible_so_allocation_rows(doc, project=None):
	rows = [
		r for r in (doc.sales_order_status_information or [])
		if r.status in ("To Deliver", "To Deliver and Bill")
	]
	if project:
		rows = [r for r in rows if not r.project or r.project == project]
	return rows


def _parse_allocations(allocations):
	if isinstance(allocations, str):
		import json

		allocations = json.loads(allocations)
	out = []
	for a in allocations or []:
		so = (a.get("sales_order") or "").strip()
		if not so:
			continue
		items = [
			{"so_detail": (it.get("so_detail") or "").strip(), "hours": flt(it.get("hours"))}
			for it in (a.get("items") or [])
			if (it.get("so_detail") or "").strip() and flt(it.get("hours")) > 0
		]
		if items:
			out.append({"sales_order": so, "items": items})
	return out


def _existing_draft_dn_hours(doc):
	"""Sum of hours already sitting in draft Delivery Notes for this MIS, keyed by Sales Order."""
	totals = {}
	for dn in _delivery_notes_of_mis(doc.name):
		if dn.docstatus == 0 and dn.sales_order:
			totals[dn.sales_order] = flt(totals.get(dn.sales_order, 0)) + dn.hours
	return totals


def _person_billable_hours(doc, project):
	"""Billable hours per person on `project` in this MIS (#2413), from the timesheet rows, in the order
	of the timesheet table. When Billable Hours was typed (#2290), they are scaled like the project's."""
	people = {}
	for r in doc.get("timesheets_table") or []:
		if r.project != project or not r.employee:
			continue
		person = people.setdefault(r.employee, frappe._dict(
			employee=r.employee, employee_name=(r.employee_name or r.employee).strip(), hours=0.0))
		person.hours += flt(r.billable_hours)
	total = sum(p.hours for p in people.values())
	project_total = flt(_project_billable_hours(doc).get(project, 0))
	scale = project_total / total if total > 0.0001 and abs(project_total - total) > 0.0001 else 1
	out = []
	for p in people.values():
		p.hours = flt(p.hours * scale, 2)
		if p.hours > 0.0001:
			out.append(p)
	return out


def _name_pattern(name):
	"""A name as whole words, any whitespace between them, case-insensitive: "Raffael" does not match "Raffaela"."""
	import re

	words = [re.escape(w) for w in (name or "").split()]
	return re.compile(r"(?<!\w)" + r"\s+".join(words) + r"(?!\w)", re.IGNORECASE) if words else None


def _first_name(name):
	return ((name or "").split() or [""])[0].lower()


def _match_line_to_employee(lines, people, taken_lines=None, matched_people=None, mis_names=None):
	"""Match people to Sales Order lines by the name in the line's description (#2413), no new field.
	Only lines in time units take part. The full employee name wins; a first name is enough only when no one
	else on the MIS has the same first name. A line matches one person and a person one line: when a name
	is on several lines, the first line with open hours wins, else the first line.
	`taken_lines` / `matched_people` (sets) carry matches across Sales Orders. `mis_names`: {employee: name} of
	everyone on the MIS, any project, for the first-name check (default: `people`). Returns {so_detail: employee}."""
	from html import unescape

	from frappe.utils import strip_html

	taken_lines = set() if taken_lines is None else taken_lines
	matched_people = set() if matched_people is None else matched_people
	texts = {
		line.name: " ".join(unescape(strip_html(line.get("description") or "")).split())
		for line in lines if line.get("hours_factor")
	}
	if mis_names is None:
		mis_names = {p.employee: p.employee_name for p in people}
	first_names = {}
	for name in mis_names.values():
		first_names[_first_name(name)] = first_names.get(_first_name(name), 0) + 1

	def by_name(p, full):
		if full:
			return p.employee_name
		parts = p.employee_name.split()
		# a one-word name is already its full name; a shared first name never matches alone
		return parts[0] if len(parts) > 1 and first_names.get(_first_name(parts[0])) == 1 else None

	matches = {}
	for full in (True, False):
		for p in people:
			if p.employee in matched_people:
				continue
			pattern = _name_pattern(by_name(p, full))
			if not pattern:
				continue
			candidates = [l for l in lines if l.name in texts and l.name not in taken_lines and pattern.search(texts[l.name])]
			if not candidates:
				continue
			line = next((l for l in candidates if flt(l.qty) - flt(l.delivered_qty) > 0.0001), candidates[0])
			matches[line.name] = p.employee
			taken_lines.add(line.name)
			matched_people.add(p.employee)
	return matches


def _build_dn_allocation_rows(doc, pool, wanted=None, project=None):
	"""One row per Sales Order with all its lines (#2290). Hours are pre-filled in two passes over all Sales
	Orders (#2413): first each person's billable hours on the line with their name, then the rest of the
	pool top to bottom on the open time lines that matched no one. Every pre-fill is capped by the line's
	open hours and the pool; the user can change all of it in the dialog."""
	existing_draft_hours = _existing_draft_dn_hours(doc)
	people = _person_billable_hours(doc, project) if project else []
	person_by_id = {p.employee: p for p in people}
	mis_names = {
		r.employee: (r.employee_name or r.employee).strip()
		for r in doc.get("timesheets_table") or [] if r.employee
	}
	taken_lines, matched_people = set(), set()
	rows = []
	for r in _eligible_so_allocation_rows(doc, project):
		if wanted is not None and r.sales_order not in wanted:
			continue
		lines = _so_all_items(r.sales_order)
		matches = _match_line_to_employee(lines, people, taken_lines, matched_people, mis_names)
		item_rows = []
		for i in lines:
			# open quantity in the line's unit, open hours = that times the line's hours per unit (#2412)
			remaining = max(flt(flt(i.qty) - flt(i.delivered_qty), 3), 0)
			person = person_by_id.get(matches.get(i.name))
			item_rows.append({
				"so_detail": i.name,
				"item_code": i.item_code,
				"item_name": i.item_name,
				"uom": i.uom,
				"counts_as_hours": 1 if i.counts_as_hours else 0,
				"hours_factor": flt(i.hours_factor),
				"remaining_qty": remaining,
				"remaining_hours": flt(remaining * (i.hours_factor or 0), 2),
				"allocated_hours": 0,
				"employee": person.employee if person else "",
				"employee_name": person.employee_name if person else "",
				"person_hours": person.hours if person else 0,
			})
		if not item_rows:
			continue
		rows.append({
			"sales_order": r.sales_order,
			"project": r.project or "",
			"items": item_rows,
			"so_remaining_hrs": flt(sum(it["remaining_hours"] for it in item_rows), 2),
			"existing_draft_hours": flt(existing_draft_hours.get(r.sales_order, 0)),
		})

	def fill(item, hours):
		nonlocal pool
		alloc = flt(min(hours, item["remaining_hours"], pool), 2) if item["remaining_hours"] > 0.0001 and pool > 0 else 0
		item["allocated_hours"] = max(alloc, 0)
		pool = flt(pool - item["allocated_hours"], 2)

	items = [it for row in rows for it in row["items"]]
	for it in items:
		if it["employee"]:
			fill(it, it["person_hours"])
	for it in items:
		if not it["employee"]:
			fill(it, it["remaining_hours"])
	return rows


def _dn_allocation_people(rows, people):
	"""Billable hours per person for the dialog (#2413), with the line their hours went to, if any."""
	line_of = {
		it["employee"]: {"sales_order": row["sales_order"], "so_detail": it["so_detail"]}
		for row in rows for it in row["items"] if it.get("employee")
	}
	return [
		{"employee": p.employee, "employee_name": p.employee_name, "hours": p.hours, **(line_of.get(p.employee) or {})}
		for p in people
	]


def _project_hours_row(doc, project):
	row = next((r for r in (doc.project_hours or []) if r.project == project), None)
	if not row:
		frappe.throw(frappe._("Project {0} has no billable hours on this Monthly Implementation Summary.").format(project))
	return row


def _project_billable_hours(doc):
	"""Billable hours per project. When Billable Hours was typed on the MIS (#2290), every project's
	timesheet hours are scaled by the same factor, so they add up to the typed total."""
	hours = {r.project: flt(r.billable_hours) for r in (doc.project_hours or []) if r.project}
	if not cint(doc.get("billable_hours_manual")):
		return hours
	total = sum(hours.values())
	typed = flt(doc.billable_hours)
	if total <= 0.0001:
		# no timesheet hours to scale: a single project gets the typed total
		return {p: typed for p in hours} if len(hours) == 1 else hours
	return {p: flt(h * typed / total, 2) for p, h in hours.items()}


def _project_remaining_hours(doc, project):
	_project_hours_row(doc, project)
	delivered = flt(_delivered_hours_by_project(doc).get(project, 0))
	return flt(flt(_project_billable_hours(doc).get(project, 0)) - delivered, 2)


@frappe.whitelist()
def get_dn_allocation_project_summary(docname: str, timesheets=None):
	_require_docname(docname)
	doc = frappe.get_doc("Monthly Implementation Summary", docname)
	projects = [r.project for r in (doc.project_hours or []) if r.project]
	labels = (
		dict(frappe.get_all("Project", filters={"name": ["in", projects]}, fields=["name", "project_name"], as_list=True))
		if projects else {}
	)

	if timesheets:
		ts_names = set(_parse_timesheet_names(timesheets))
		totals = {}
		for r in doc.timesheets_table or []:
			if r.timesheet in ts_names and r.project:
				totals[r.project] = flt(totals.get(r.project, 0)) + flt(r.billable_hours)
		rows = [
			{"project": p, "project_name": labels.get(p) or p, "hours": flt(h, 2)}
			for p, h in sorted(totals.items())
		]
		return {"rows": rows}

	delivered_by_project = _delivered_hours_by_project(doc)
	billable_by_project = _project_billable_hours(doc)
	rows = []
	for r in doc.project_hours or []:
		if not r.project:
			continue
		remaining = flt(flt(billable_by_project.get(r.project, 0)) - flt(delivered_by_project.get(r.project, 0)), 2)
		if remaining > 0.0001:
			rows.append({"project": r.project, "project_name": labels.get(r.project) or r.project, "hours": remaining})
	return {"rows": rows}


@frappe.whitelist()
def get_dn_allocation_preview(docname: str, project: str, sales_orders=None):
	_require_docname(docname)
	doc = frappe.get_doc("Monthly Implementation Summary", docname)
	# the answer holds each person's billable hours (#2413)
	doc.check_permission("read")
	pool = _project_remaining_hours(doc, project)
	wanted = set(_parse_timesheet_names(sales_orders)) if sales_orders else None
	rows = _build_dn_allocation_rows(doc, pool, wanted, project)
	people = _dn_allocation_people(rows, _person_billable_hours(doc, project))
	return {"rows": rows, "remaining_hours": pool, "people": people}


def _create_dns_for_allocations(doc, allocations, pool, project, stamp_fn=None):
	eligible_so = {r.sales_order for r in _eligible_so_allocation_rows(doc, project)}
	created = []
	for a in _parse_allocations(allocations):
		so = a["sales_order"]
		if so not in eligible_so:
			frappe.throw(frappe._("Sales Order {0} is not eligible for delivery against Project {1}.").format(so, project))
		so_lines = {i.name: i for i in _so_all_items(so)}
		so_items, so_total = [], 0.0
		for it in a["items"]:
			so_detail, hours = it["so_detail"], flt(it["hours"], 2)
			if so_detail not in so_lines:
				frappe.throw(frappe._("Sales Order Item {0} is not a line of Sales Order {1}.").format(so_detail, so))
			# Any line of the Sales Order may get hours, also one that is fully delivered or has fewer
			# hours open: billing extra hours can be part of the customer agreement (#2290).
			# Only lines in hours use up the project's remaining billable hours.
			so_items.append({"so_detail": so_detail, "hours": hours})
			if so_lines[so_detail].counts_as_hours:
				so_total += hours
		if not so_items:
			continue
		if so_total > pool + 0.0001:
			frappe.throw(frappe._("Hours for {0} exceed the remaining billable hours ({1}).").format(so, pool))
		dn_name = doc._create_dn_for_so_hours(
			so, so_items, project, skip_default_stamp=bool(stamp_fn), counted_hours=so_total
		)
		if stamp_fn:
			stamp_fn(dn_name, so_total)
		created.append(dn_name)
		doc.delivered_hours = flt(doc.delivered_hours) + so_total
		pool = flt(pool - so_total, 2)
	return created


def _save_after_dn_creation(doc):
	doc.reload()
	doc._recalculate_delivered_hours()
	doc._sync_timesheet_delivery_note_column()
	doc.flags.ignore_permissions = True
	doc.flags.ignore_validate_update_after_submit = True
	doc.save()


@frappe.whitelist()
def create_dns_from_allocations(docname: str, project: str, allocations):
	_require_docname(docname)
	doc = frappe.get_doc("Monthly Implementation Summary", docname)
	if doc.status == "Closed":
		frappe.throw(frappe._("This Monthly Implementation Summary is closed."))

	pool = _project_remaining_hours(doc, project)
	created = _create_dns_for_allocations(doc, allocations, pool, project)
	if created:
		_save_after_dn_creation(doc)
	return {"status": "ok", "created": created}


@frappe.whitelist()
def set_mis_open_status(docname: str, closed):
	_require_docname(docname)
	frappe.has_permission("Monthly Implementation Summary", "submit", docname, throw=True)
	frappe.get_doc("Monthly Implementation Summary", docname).set_open_status(cint(closed))
	return {"status": "ok"}



def _submit_docs_in_mis(docname, names, doctype, child_fieldname, allowed_fn):
	"""Shared body for submit_delivery_notes_in_mis / submit_sales_invoices_in_mis."""
	_require_docname(docname)
	doc = frappe.get_doc("Monthly Implementation Summary", docname)
	doc.check_permission("write")

	target_names = _parse_timesheet_names(names)
	if not target_names:
		return {"submitted": 0, "already_submitted": 0, "failed": 0, "failed_details": []}

	allowed = allowed_fn(doc.name)

	submitted = 0
	already_submitted = 0
	failed_details = []

	for name in target_names:
		if name not in allowed:
			failed_details.append({child_fieldname: name, "error": "Not part of this MIS."})
			continue
		if not frappe.db.exists(doctype, name):
			failed_details.append({child_fieldname: name, "error": f"{doctype} not found."})
			continue
		docstatus = cint(frappe.db.get_value(doctype, name, "docstatus") or 0)
		if docstatus == 2:
			failed_details.append({child_fieldname: name, "error": f"{doctype} is cancelled."})
			continue
		if docstatus == 1:
			already_submitted += 1
			continue
		try:
			target_doc = frappe.get_doc(doctype, name)
			target_doc.check_permission("submit")
			target_doc.submit()
			submitted += 1
		except Exception as e:
			failed_details.append({child_fieldname: name, "error": str(e)})

	return {
		"submitted": submitted,
		"already_submitted": already_submitted,
		"failed": len(failed_details),
		"failed_details": failed_details,
	}


@frappe.whitelist()
def submit_delivery_notes_in_mis(docname: str, delivery_notes):
	return _submit_docs_in_mis(
		docname, delivery_notes, "Delivery Note", "delivery_note",
		lambda mis: {dn.delivery_note for dn in _delivery_notes_of_mis(mis)},
	)


@frappe.whitelist()
def submit_sales_invoices_in_mis(docname: str, sales_invoices):
	return _submit_docs_in_mis(
		docname, sales_invoices, "Sales Invoice", "sales_invoice",
		lambda mis: {si.sales_invoice for si in _sales_invoices_of_mis(mis)},
	)


def _find_existing_sales_invoice_for_delivery_note(delivery_note):
	if not delivery_note:
		return None

	row = frappe.db.sql(
		"""
		select distinct si.name
		from `tabSales Invoice` si
		inner join `tabSales Invoice Item` sii on sii.parent = si.name
		where si.docstatus != 2
			and (
				sii.delivery_note = %(delivery_note)s
				or sii.dn_detail in (
					select dni.name
					from `tabDelivery Note Item` dni
					where dni.parent = %(delivery_note)s
				)
			)
		order by si.creation desc
		limit 1
		""",
		{"delivery_note": delivery_note},
		as_dict=True,
	)
	if row:
		return row[0].name

	if frappe.db.has_column("Sales Invoice", "against_delivery_note"):
		si = frappe.db.get_value(
			"Sales Invoice",
			{"against_delivery_note": delivery_note, "docstatus": ["!=", 2]},
			"name",
		)
		if si:
			return si

	return None


def _timesheet_is_pending_for_approval(docstatus, status=None):
	status_norm = (status or "").strip().lower()
	if status_norm:
		return status_norm == "draft"

	if cint(docstatus) == 2:
		return False
	if cint(docstatus) == 1:
		return False
	return True


def _parse_timesheet_names(timesheets):
	if not timesheets:
		return []
	if isinstance(timesheets, str):
		try:
			import json

			timesheets = json.loads(timesheets)
		except Exception:
			timesheets = [timesheets]
	if not isinstance(timesheets, (list, tuple, set)):
		return []
	out = []
	seen = set()
	for ts in timesheets:
		name = (str(ts or "")).strip()
		if not name or name in seen:
			continue
		seen.add(name)
		out.append(name)
	return out


def _parse_timesheet_billable_rows(rows):
	if not rows:
		return []
	if isinstance(rows, str):
		try:
			import json

			rows = json.loads(rows)
		except Exception:
			return []
	if not isinstance(rows, (list, tuple)):
		return []
	out = []
	for row in rows:
		if not isinstance(row, dict):
			continue
		ts_name = (str(row.get("timesheet") or "")).strip()
		if not ts_name:
			continue
		out.append({
			"timesheet": ts_name,
			"project": (str(row.get("project") or "")).strip() or None,
			"billable_hours": flt(row.get("billable_hours")),
		})
	return out


def _set_timesheet_billable_hours(ts_doc, target_billable_hours, project=None):
	"""Spread `target_billable_hours` over the time logs of `project` (all logs when no project is given).
	An MIS row is one Timesheet and project (#2275), so the other projects' logs keep their billing hours."""
	if cint(ts_doc.docstatus) != 0:
		frappe.throw(frappe._("Timesheet {0} is not in Draft.").format(frappe.bold(ts_doc.name)))

	logs = [log for log in (ts_doc.get("time_logs") or []) if not project or log.project == project]
	if not logs:
		frappe.throw(frappe._("Timesheet {0} has no time logs.").format(frappe.bold(ts_doc.name)))

	target = max(flt(target_billable_hours), 0)
	total_hours = flt(sum(flt(getattr(log, "hours", 0)) for log in logs))

	if target > total_hours + 0.0001:
		frappe.throw(
			frappe._(
				"Billable hours ({0}) cannot exceed total hours ({1}) on {2}."
			).format(frappe.bold(target), frappe.bold(total_hours), frappe.bold(ts_doc.name))
		)

	if target >= total_hours - 0.0001:
		for log in logs:
			log.billing_hours = flt(getattr(log, "hours", 0))
	else:
		running = 0.0
		for idx, log in enumerate(logs):
			if idx == len(logs) - 1:
				bill = flt(target - running, 2)
			else:
				bill = flt(target * flt(getattr(log, "hours", 0)) / total_hours, 2)
				running += bill
			log.billing_hours = min(max(bill, 0), flt(getattr(log, "hours", 0)))

	# ERPNext's Timesheet.update_billing_hours resets billing hours on save: 0 on a billable log
	# becomes the full hours, and any hours on a non-billable log become 0 (#2290).
	# The Billable flag follows the hours, so the edit survives the save.
	for log in logs:
		log.is_billable = 1 if flt(log.billing_hours) > 0 else 0

	ts_doc.save(ignore_permissions=True)
	ts_doc.reload()
	total_billable_hours = flt(sum(flt(getattr(log, "billing_hours", 0)) for log in (ts_doc.time_logs or [])), 2)
	frappe.db.set_value(
		"Timesheet",
		ts_doc.name,
		{"total_billable_hours": total_billable_hours},
		update_modified=False,
	)


@frappe.whitelist()
def get_timesheet_approval_rows(docname: str):
	_require_docname(docname)
	doc = frappe.get_doc("Monthly Implementation Summary", docname)
	doc.check_permission("read")

	base_rows = list(doc.timesheets_table or [])
	timesheet_names = [
		(str(getattr(r, "timesheet", "") or "").strip())
		for r in base_rows
		if (str(getattr(r, "timesheet", "") or "").strip())
	]
	meta_by_name = {}
	if timesheet_names:
		ts_has_status = frappe.db.has_column("Timesheet", "status")
		ts_fields = ["name", "docstatus"]
		if ts_has_status:
			ts_fields.append("status")
		for ts in frappe.get_all(
			"Timesheet",
			filters={"name": ["in", list(set(timesheet_names))]},
			fields=ts_fields,
		):
			meta_by_name[ts.name] = ts

	result = []
	for row in base_rows:
		ts_name = (getattr(row, "timesheet", "") or "").strip()
		emp_name = (getattr(row, "employee_name", "") or "").strip()
		row_project = (getattr(row, "project", "") or "").strip()
		row_employee = (getattr(row, "employee", "") or "").strip()
		meta = meta_by_name.get(ts_name)
		docstatus = cint(meta.docstatus) if meta else 0
		status = (meta.status if meta else "") or ""
		is_pending = _timesheet_is_pending_for_approval(docstatus, status)

		if not is_pending:
			continue

		result.append(
			{
				"timesheet": ts_name,
				"date": str(getattr(row, "date", "") or ""),
				"employee_name": emp_name,
				"employee": row_employee,
				"project": row_project,
				"total_hours": flt(getattr(row, "total_hours", 0)),
				"billable_hours": flt(getattr(row, "billable_hours", 0)),
				"description": (getattr(row, "description", "") or ""),
				"rating": (getattr(row, "rating", "") or ""),
				"delivery_note": (getattr(row, "delivery_note", "") or ""),
				"docstatus": docstatus,
				"status": status,
				"is_pending": 1 if is_pending else 0,
			}
		)

	return result


def _hours_text(hours):
	return f"{flt(hours, 2):g}"


def _billable_by_timesheet_row(doc):
	return {
		(r.timesheet, r.project or ""): flt(r.billable_hours, 2)
		for r in (doc.timesheets_table or []) if r.timesheet
	}


def _log_billable_change(doc, before_total, before_rows):
	"""Billable hours edited from the MIS show in its Activity: the MIS total and each changed
	Timesheet row, old -> new (#2290)."""
	num = _hours_text
	after_total, after_rows = flt(doc.billable_hours, 2), _billable_by_timesheet_row(doc)
	lines = [
		frappe._("{0} ({1}): {2} → {3}").format(ts, project or "-", num(before_rows.get((ts, project), 0)), num(hours))
		for (ts, project), hours in after_rows.items()
		if abs(hours - before_rows.get((ts, project), 0)) >= 0.005
	]
	if not lines and abs(after_total - flt(before_total, 2)) < 0.005:
		return
	text = frappe._("changed Billable Hours from {0} to {1}").format(num(before_total), num(after_total))
	if lines:
		text += "<br>" + "<br>".join(lines)
	doc.add_comment("Info", text)


@frappe.whitelist()
def save_timesheet_billable_in_mis(docname: str, rows):
	_require_docname(docname)
	doc = frappe.get_doc("Monthly Implementation Summary", docname)
	doc.check_permission("read")

	updates = _parse_timesheet_billable_rows(rows)
	if not updates:
		return {"updated": 0, "failed": 0, "failed_details": []}

	allowed = {
		(str(getattr(r, "timesheet", "") or "")).strip()
		for r in (doc.timesheets_table or [])
		if (str(getattr(r, "timesheet", "") or "")).strip()
	}

	updated = 0
	updated_timesheets = []
	failed_details = []

	for row in updates:
		ts_name = row["timesheet"]
		if ts_name not in allowed:
			failed_details.append({"timesheet": ts_name, "error": "Timesheet is not part of this MIS."})
			continue
		if not frappe.db.exists("Timesheet", ts_name):
			failed_details.append({"timesheet": ts_name, "error": "Timesheet not found."})
			continue

		try:
			ts_doc = frappe.get_doc("Timesheet", ts_name)
			# MIS action should be able to persist draft-hour corrections for linked timesheets.
			_set_timesheet_billable_hours(ts_doc, row["billable_hours"], row["project"])
			updated += 1
			updated_timesheets.append(ts_name)
		except Exception as e:
			failed_details.append({"timesheet": ts_name, "error": str(e)})

	if updated:
		before_total, before_rows = flt(doc.billable_hours), _billable_by_timesheet_row(doc)
		doc.reload()
		doc.set_timesheets_table()
		doc._recalculate_totals_from_timesheets_table()
		doc.flags.ignore_permissions = True
		doc.flags.ignore_validate_update_after_submit = True
		doc.flags.billable_from_timesheets = True
		doc.save()
		_log_billable_change(doc, before_total, before_rows)
		frappe.db.commit()

	return {
		"updated": updated,
		"updated_timesheets": updated_timesheets,
		"requested": len(updates),
		"failed": len(failed_details),
		"failed_details": failed_details,
	}


def refresh_mis_timesheet_hours(mis_name, exclude_timesheet=None):
	"""Re-read the MIS's timesheets and recalculate Total / Billable Hours. Closed MIS are left alone."""
	doc = frappe.get_doc("Monthly Implementation Summary", mis_name)
	if cint(doc.docstatus) == 2 or doc.is_closed():
		return
	if exclude_timesheet:
		doc.flags.exclude_timesheets = {exclude_timesheet}
	doc.set_timesheets_table()
	# Summed here and not left to validate: a submitted MIS is saved without validate, and
	# validate keeps the old totals when the last timesheet is gone (deleted or cancelled).
	rows = doc.timesheets_table or []
	doc.total_hours = flt(sum(flt(r.total_hours) for r in rows), 2)
	if cint(doc.billable_hours_manual):
		# A typed Billable Hours stays (#2290). On a Draft, validate keeps it within Total Hours
		# and logs that; a submitted MIS skips validate, so cap it here.
		if cint(doc.docstatus) == 1 and flt(doc.billable_hours, 2) > doc.total_hours:
			doc.billable_hours = doc.total_hours
	else:
		doc.billable_hours = flt(sum(flt(r.billable_hours) for r in rows), 2)
		doc.flags.billable_from_timesheets = True
	doc.flags.ignore_permissions = True
	doc.flags.ignore_validate_update_after_submit = True
	doc.flags.timesheet_refresh = True
	doc.save()


def refresh_mis_timesheet_hours_job(mis_name):
	"""Background job: refresh one MIS after a Timesheet change was committed.

	Runs in its own short transaction, so users logging time at the same moment never
	wait on (or deadlock over) the MIS row inside their Timesheet save. Each job re-reads
	all timesheets, so if two jobs collide on the same MIS, retrying is enough.
	"""
	for attempt in range(3):
		try:
			if not frappe.db.exists("Monthly Implementation Summary", mis_name):
				return
			refresh_mis_timesheet_hours(mis_name)
			frappe.db.commit()
			return
		except (frappe.TimestampMismatchError, frappe.QueryDeadlockError, frappe.QueryTimeoutError):
			frappe.db.rollback()
			if attempt == 2:
				raise


def _mis_names_for_timesheet(ts):
	"""Draft / submitted MIS that hold this Timesheet or cover its Implementation and month."""
	names = set(frappe.get_all(
		"Timesheets",
		filters={"parenttype": "Monthly Implementation Summary", "timesheet": ts.name},
		pluck="parent",
	))
	projects = {r.project for r in (ts.time_logs or []) if r.project}
	implementations = set(frappe.get_all(
		"Project", filters={"name": ["in", list(projects)], "custom_implementation": ["is", "set"]},
		pluck="custom_implementation",
	)) if projects else set()
	if implementations and ts.start_date:
		d = getdate(ts.start_date)
		names.update(frappe.get_all(
			"Monthly Implementation Summary",
			filters={
				"implementation": ["in", list(implementations)],
				"year": str(d.year),
				"month": list(MONTH_NAME_TO_NUM)[d.month - 1],
			},
			pluck="name",
		))
	if not names:
		return []
	return frappe.get_all(
		"Monthly Implementation Summary",
		filters={"name": ["in", list(names)], "docstatus": ["in", [0, 1]]},
		pluck="name",
	)


def _timesheet_mis_fingerprint(ts):
	"""What an MIS shows of a Timesheet; a draft save that changes none of it needs no refresh.
	Hours are compared per project, as the MIS shows them (#2275): moving hours between
	projects or changing a log's Billable flag keeps the totals but changes the MIS rows."""
	per_project = {}
	for r in ts.get("time_logs") or []:
		if not r.project:
			continue
		hours, billable = per_project.get(r.project, (0, 0))
		per_project[r.project] = (
			hours + flt(r.hours),
			billable + (flt(r.billing_hours) if cint(r.is_billable) else 0),
		)
	return (
		str(ts.get("start_date") or ""),
		ts.get("custom_rating") or "",
		ts.get("note") or "",
		ts.get("employee") or "",
		tuple(sorted((p, flt(h, 6), flt(b, 6)) for p, (h, b) in per_project.items())),
	)


def _is_running_month_mis(creation, year, month):
	"""
	A running-month MIS is created on or before the last day of its own month (on the
	1st by the scheduler). MIS made the old way are created after their month has
	ended, so they are never treated as running-month MIS and keep their old behaviour.
	"""
	_from, to_date = _get_month_date_range(year, month)
	if not creation or not to_date:
		return False
	return getdate(creation) <= getdate(to_date)


def _running_month_draft_mis(names):
	"""Of these MIS, the Draft ones that were created during their own month."""
	if not names:
		return []
	rows = frappe.get_all(
		"Monthly Implementation Summary",
		filters={"name": ["in", list(names)], "docstatus": 0},
		fields=["name", "creation", "year", "month"],
	)
	return [r.name for r in rows if _is_running_month_mis(r.creation, r.year, r.month)]


def refresh_mis_on_timesheet_save(doc, method=None):
	"""Timesheet on_update (draft save): the running month's MIS fills up as time is logged.

	Only **Draft running-month** MIS are refreshed here. MIS made the old way (after
	their month ended) and submitted MIS keep the #1629 behaviour: refresh on
	Timesheet submit / cancel only.
	"""
	before = doc.get_doc_before_save()
	if before and _timesheet_mis_fingerprint(before) == _timesheet_mis_fingerprint(doc):
		return
	refresh_mis_hours_on_timesheet_change(doc, method, running_month_only=True)


def refresh_mis_on_timesheet_trash(doc, method=None):
	"""Timesheet on_trash: drop a deleted draft Timesheet from the running month's Draft MIS.

	on_trash runs before Frappe's link check, so the delete is no longer blocked by the
	MIS row. This one runs in the Timesheet's transaction (not as a job): the row must be
	gone before the link check. MIS made the old way and submitted MIS are left alone:
	they still block the delete, as before.
	"""
	for mis_name in _running_month_draft_mis(_mis_names_for_timesheet(doc)):
		frappe.db.savepoint("mis_refresh")
		try:
			refresh_mis_timesheet_hours(mis_name, exclude_timesheet=doc.name)
		except Exception:
			# Undo a half-saved MIS; the link check then reports why the delete can't go on.
			frappe.db.rollback(save_point="mis_refresh")
			frappe.log_error(title=f"MIS refresh on Timesheet delete failed: {mis_name}")


def refresh_mis_hours_on_timesheet_change(doc, method=None, running_month_only=False):
	"""Timesheet on_submit / on_cancel: keep the hours of its MIS current (#1629).

	The refresh is queued as a background job that starts after the Timesheet is
	committed, so the Timesheet save never waits on the MIS.
	"""
	skip = doc.flags.get("mis_refreshed_by_caller")
	names = _mis_names_for_timesheet(doc)
	if running_month_only:
		names = _running_month_draft_mis(names)
	for mis_name in names:
		if mis_name == skip:
			continue
		frappe.enqueue(
			"phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.refresh_mis_timesheet_hours_job",
			queue="short",
			enqueue_after_commit=True,
			mis_name=mis_name,
		)


@frappe.whitelist()
def approve_timesheets_in_mis(docname: str, timesheets):
	_require_docname(docname)
	doc = frappe.get_doc("Monthly Implementation Summary", docname)
	doc.check_permission("read")

	selected = _parse_timesheet_names(timesheets)
	if not selected:
		return {"approved": 0, "already_approved": 0, "failed": 0, "failed_details": []}

	allowed = {
		(str(getattr(r, "timesheet", "") or "")).strip()
		for r in (doc.timesheets_table or [])
		if (str(getattr(r, "timesheet", "") or "")).strip()
	}

	approved = 0
	already_approved = 0
	failed_details = []

	for ts_name in selected:
		if ts_name not in allowed:
			failed_details.append({"timesheet": ts_name, "error": "Timesheet is not part of this MIS."})
			continue
		if not frappe.db.exists("Timesheet", ts_name):
			failed_details.append({"timesheet": ts_name, "error": "Timesheet not found."})
			continue

		try:
			ts_doc = frappe.get_doc("Timesheet", ts_name)
			ts_doc.check_permission("submit")
			if not _timesheet_is_pending_for_approval(
				ts_doc.docstatus,
				getattr(ts_doc, "status", None),
			):
				already_approved += 1
				continue

			if cint(ts_doc.docstatus) == 0:
				# This MIS is refreshed once below, not once per Timesheet by the on_submit hook.
				ts_doc.flags.mis_refreshed_by_caller = doc.name
				ts_doc.submit()

			approved += 1
		except Exception as e:
			failed_details.append({"timesheet": ts_name, "error": str(e)})

	if approved:
		# Keep the approvals even if the MIS refresh below fails.
		frappe.db.commit()
		try:
			refresh_mis_timesheet_hours(doc.name)
			frappe.db.commit()
		except Exception:
			# Safe: the approvals and their after-commit work were committed above, so this
			# only discards the half-done refresh.
			frappe.db.rollback()
			frappe.log_error(title=f"MIS refresh after timesheet approval failed: {doc.name}")
			# Try again in the background, where a collision with another refresh is retried.
			frappe.enqueue(
				"phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.refresh_mis_timesheet_hours_job",
				queue="short",
				mis_name=doc.name,
			)

	return {
		"approved": approved,
		"already_approved": already_approved,
		"failed": len(failed_details),
		"failed_details": failed_details,
	}


@frappe.whitelist()
def create_sales_invoice_from_mis(docname: str, delivery_note: str = None):
	_require_docname(docname)
	doc = frappe.get_doc("Monthly Implementation Summary", docname)
	doc.check_permission("read")
	if doc.status == "Closed":
		frappe.throw(frappe._("This Monthly Implementation Summary is closed."))

	if not delivery_note:
		frappe.throw(frappe._("Delivery Note is required to create a Sales Invoice."))

	delivery_note = delivery_note.strip()

	if not frappe.db.exists("Delivery Note", delivery_note):
		frappe.throw(frappe._("Delivery Note {0} does not exist.").format(frappe.bold(delivery_note)))

	dn_docstatus = cint(frappe.db.get_value("Delivery Note", delivery_note, "docstatus") or 0)
	if dn_docstatus == 2:
		frappe.throw(frappe._("Delivery Note {0} is cancelled.").format(frappe.bold(delivery_note)))
	if dn_docstatus != 1:
		frappe.throw(
			frappe._("Delivery Note {0} must be submitted before creating a Sales Invoice.").format(
				frappe.bold(delivery_note)
			)
		)

	if not frappe.has_permission("Sales Invoice", "create"):
		raise frappe.PermissionError

	existing_si = _find_existing_sales_invoice_for_delivery_note(delivery_note)
	if existing_si:
		existing_si_docstatus = cint(frappe.db.get_value("Sales Invoice", existing_si, "docstatus") or 0)
		if existing_si_docstatus == 0:
			# Draft SI exists: point it at this MIS (if it points nowhere yet) and return it
			if not frappe.db.get_value("Sales Invoice", existing_si, MIS_LINK_FIELD):
				frappe.db.set_value("Sales Invoice", existing_si, MIS_LINK_FIELD, doc.name, update_modified=False)
			return {"status": "ok", "sales_invoice": existing_si}
		si_link = frappe.utils.get_link_to_form("Sales Invoice", existing_si)
		frappe.throw(
			frappe._("A Sales Invoice {0} already exists for Delivery Note {1}.").format(
				si_link, frappe.bold(delivery_note)
			)
		)

	from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_invoice

	si_doc = make_sales_invoice(delivery_note)
	if not si_doc or not getattr(si_doc, "items", None):
		frappe.throw(
			frappe._("No billable items available to create Sales Invoice from Delivery Note {0}.").format(
				frappe.bold(delivery_note)
			)
		)

	si_doc.set(MIS_LINK_FIELD, doc.name)
	si_doc.insert()

	return {"status": "ok", "sales_invoice": si_doc.name}


def _mirror_dn_items_into_mis(docname, dn_name):
	"""Mirror a linked Delivery Note's line items into delivery_note_item for display/audit —
	replaces any rows previously mirrored from the same DN."""
	if not docname or not dn_name:
		return
	dn_doc = frappe.get_doc("Delivery Note", dn_name)
	doc = frappe.get_doc("Monthly Implementation Summary", docname)
	doc.reload()
	doc.delivery_note_item = [r for r in (doc.delivery_note_item or []) if r.custom_ref_doc != dn_name]
	for item in dn_doc.items:
		doc.append("delivery_note_item", {
			"item_code": item.item_code,
			"item_name": item.item_name,
			"description": item.description,
			"item_group": item.item_group,
			"qty": item.qty,
			"stock_uom": item.stock_uom,
			"uom": item.uom,
			"conversion_factor": item.conversion_factor,
			"rate": item.rate,
			"amount": item.amount,
			"expense_account": item.expense_account,
			"cost_center": item.cost_center,
			"custom_ref_doc": dn_name,
		})
	doc.flags.ignore_permissions = True
	doc.flags.ignore_validate_update_after_submit = True
	doc.save()


def _open_mis_for_implementations(implementations):
	"""Draft/submitted MIS for any of the given Implementations — used to catch Sales Order /
	Delivery Note / Sales Invoice changes made entirely outside the MIS UI."""
	names = set()
	for impl in implementations:
		if not impl:
			continue
		names.update(frappe.get_all(
			"Monthly Implementation Summary",
			filters={"implementation": impl, "docstatus": ["in", [0, 1]]},
			pluck="name",
		))
	return names


def _implementations_for_delivery_note(dn):
	impl = {getattr(dn, "custom_implementation", None)}
	for item in dn.get("items") or []:
		so = getattr(item, "against_sales_order", None)
		if so:
			impl.add(frappe.db.get_value("Sales Order", so, "custom_implementation"))
	impl.discard(None)
	return impl


def _implementations_for_sales_invoice(si):
	impl = set()
	for item in si.get("items") or []:
		so = getattr(item, "sales_order", None)
		dn = getattr(item, "delivery_note", None)
		if so:
			impl.add(frappe.db.get_value("Sales Order", so, "custom_implementation"))
		if dn:
			impl.add(frappe.db.get_value("Delivery Note", dn, "custom_implementation"))
	impl.discard(None)
	return impl


def _mis_after_dn_submit(dn):
	"""(mis_names_get_timesheet_stamp, mis_names_to_save) for this submitted Delivery Note."""
	stamp = set()
	n = dn.get(MIS_LINK_FIELD)
	if n and cint(frappe.db.get_value("Monthly Implementation Summary", n, "docstatus")) != 2:
		stamp.add(n)
	for n in frappe.get_all(
		"Delivery Note Item",
		filters={"parent": dn.name, "custom_against_monthly_implementation_summary": ["is", "set"]},
		pluck="custom_against_monthly_implementation_summary",
	):
		if n:
			stamp.add(n)
	for n in frappe.get_all(
		"Delivery Note Item",
		filters={"parenttype": "Monthly Implementation Summary", "custom_ref_doc": dn.name},
		pluck="parent",
		distinct=True,
	):
		if n and cint(frappe.db.get_value("Monthly Implementation Summary", n, "docstatus")) != 2:
			stamp.add(n)

	save = set(stamp)
	save.update(_open_mis_for_implementations(_implementations_for_delivery_note(dn)))
	return stamp, save


def update_mis_timesheets_on_delivery_note_submit(doc, method=None):
	if not doc or getattr(doc, "doctype", None) != "Delivery Note" or cint(doc.docstatus) != 1:
		return
	stamp, save = _mis_after_dn_submit(doc)
	dn_name = doc.name
	submitting = frappe.flags.get("mis_submitting")
	for mis_name in save:
		if mis_name == submitting:
			continue
		if not mis_name or not frappe.db.exists("Monthly Implementation Summary", mis_name):
			continue
		m = frappe.get_doc("Monthly Implementation Summary", mis_name)
		if m.is_closed():
			continue
		if mis_name in stamp:
			_mirror_dn_items_into_mis(mis_name, dn_name)
			m.reload()  # mirror wrote delivery_note_item via a separate doc instance — pick it back up
			_restamp_amended_delivery_note(m, doc)
			m._sync_timesheet_delivery_note_column()  # windowed per-DN stamps, not a blanket overwrite
			m.flags.ignore_permissions = True
			m.flags.ignore_validate_update_after_submit = True
			m.save()
		try:
			m.sync_and_auto_close()
		except Exception:
			frappe.log_error(title="MIS refresh after Delivery Note submit", message=frappe.get_traceback())


def _restamp_amended_delivery_note(mis, dn):
	"""Cancelling a Delivery Note cleared its Timesheet stamps (clear_timesheet_stamps_on_delivery_note_cancel);
	its amendment delivers the same hours again, so stamp the MIS's open Timesheets for it as the MIS does
	for a new Delivery Note.

	Only reached for a MIS in `_mis_after_dn_submit`'s stamp set, i.e. found through the DN's own MIS link
	(header or line field, both copied on Amend), the same link `_delivery_notes_of_mis` reads.
	Timesheets already stamped with this DN: it ran before (e.g. a retried hook), don't stamp twice."""
	if not dn.get("amended_from") or frappe.db.exists("Timesheet", {"custom_delivery_note": dn.name}):
		return
	own = next((d for d in _delivery_notes_of_mis(mis.name) if d.delivery_note == dn.name), None)
	if own and own.hours > 0:
		mis._stamp_timesheets_for_delivered_hours(dn.name, own.hours, own.project)


def clear_timesheet_stamps_on_delivery_note_cancel(doc, method=None):
	"""A cancelled Delivery Note no longer delivers its Timesheets: clear their stamp, so they are open for
	the next Delivery Note and the submitted Timesheets don't block the cancel (#1987). Runs in on_cancel,
	before Frappe's link check. The MIS Timesheets column only mirrors the stamp (Data, no link)."""
	if not doc or getattr(doc, "doctype", None) != "Delivery Note":
		return
	frappe.db.set_value("Timesheet", {"custom_delivery_note": doc.name}, "custom_delivery_note", None,
		update_modified=False)
	frappe.db.set_value("Timesheets", {"delivery_note": doc.name}, "delivery_note", None, update_modified=False)


def _sync_and_auto_close_mis(mis_names):
	for mis_name in mis_names:
		if not mis_name or not frappe.db.exists("Monthly Implementation Summary", mis_name):
			continue
		try:
			frappe.get_doc("Monthly Implementation Summary", mis_name).sync_and_auto_close()
		except Exception:
			frappe.log_error(title="MIS status resync", message=frappe.get_traceback())


def auto_close_fulfilled_mis():
	"""Scheduled fallback: Sales Order / Delivery Note / Sales Invoice status changes don't always
	trigger doc hooks, so periodically re-sync open MIS directly against live status."""
	open_names = frappe.get_all(
		"Monthly Implementation Summary",
		filters={"docstatus": 1, "status": "Open"},
		pluck="name",
	)
	_sync_and_auto_close_mis(open_names)


def sync_mis_status_for_source_doc(doc, method=None):
	if doc.doctype == "Delivery Note":
		mis_names = {doc.get(MIS_LINK_FIELD)}
		mis_names.update(_open_mis_for_implementations(_implementations_for_delivery_note(doc)))
	elif doc.doctype == "Sales Invoice":
		mis_names = {doc.get(MIS_LINK_FIELD)}
		dns = {item.delivery_note for item in (doc.get("items") or []) if item.get("delivery_note")}
		if dns:
			mis_names.update(frappe.get_all(
				"Delivery Note", filters={"name": ["in", list(dns)]}, pluck=MIS_LINK_FIELD,
			))
		mis_names.update(_open_mis_for_implementations(_implementations_for_sales_invoice(doc)))
	else:
		mis_names = set(_open_mis_for_implementations([getattr(doc, "custom_implementation", None)]))
	mis_names.discard(None)
	_sync_and_auto_close_mis(mis_names)


@frappe.whitelist()
def get_deliveries_overview(docname: str):
	"""Read-only overview of the Delivery Notes that point at this MIS and their Sales Invoices.
	Read live: the MIS stores no link to them (#1987)."""
	_require_docname(docname)
	doc = frappe.get_doc("Monthly Implementation Summary", docname)
	doc.check_permission("read")
	delivery_notes = _delivery_notes_of_mis(doc.name)
	invoices = _sales_invoices_of_mis(doc.name, delivery_notes)
	rows = []
	for dn in delivery_notes:
		row = dict(dn)
		row["sales_invoices"] = [
			{"sales_invoice": si.sales_invoice, "status": si.status, "docstatus": si.docstatus}
			for si in invoices
			if dn.delivery_note in si.delivery_notes
		]
		rows.append(row)
	return {
		"rows": rows,
		"delivered_hours": flt(sum(dn.hours for dn in delivery_notes if _counts_as_delivered(dn)), 2),
		"billable_hours": flt(doc.billable_hours, 2),
		"not_invoiced_hours": flt(sum(dn.hours for dn in delivery_notes if dn.status == "To Bill"), 2),
	}


# ── Sales Order hours banner (#1484) ────────────────────────────────────────

SO_RUNWAY_RED_DAYS = 28
DAYS_PER_MONTH = 30.44


def so_hours_runway(total_hours, delivered_hours, so_date, today=None):
	"""How long the remaining hours of one Sales Order last at its average monthly pace (#1484).

	rate = delivered hours / months since the SO date (at least 1 month); runway = remaining / rate.
	level is "red" when the hours are used up or last 4 weeks or less, else "orange"."""
	total = flt(total_hours, 2)
	delivered = flt(delivered_hours, 2)
	remaining = flt(total - delivered, 2)
	out = {
		"total_hours": total,
		"delivered_hours": delivered,
		"remaining_hours": remaining,
		"monthly_rate": 0,
		"runway_days": None,
		"used_up": False,
		"level": "orange",
	}
	rate = 0
	if delivered > 0.0001:
		months = 1
		if so_date:
			months = max(date_diff(getdate(today), getdate(so_date)) / DAYS_PER_MONTH, 1)
		rate = delivered / months
	return _with_runway(out, rate)


def _with_runway(out, rate):
	"""Set monthly_rate, runway_days, used_up and level from remaining_hours and a monthly rate."""
	remaining = out["remaining_hours"]
	if remaining <= 0.0001:
		out.update(used_up=True, level="red")
		return out
	if rate <= 0:
		return out  # no deliveries yet: no pace, no runway
	runway_days = remaining / rate * DAYS_PER_MONTH
	out["monthly_rate"] = flt(rate, 2)
	out["runway_days"] = flt(runway_days, 1)
	if runway_days <= SO_RUNWAY_RED_DAYS:
		out["level"] = "red"
	return out


def so_hours_total(rows):
	"""One line for the whole MIS: the Sales Orders' hours added up, and how long the remaining
	hours last at their combined monthly pace (the sum of each SO's rate).

	An over-delivered SO counts as 0 remaining, not negative, so it can't eat the other SOs' hours;
	an SO with no hours left adds nothing to the pace, since its hours can't be spent any more."""
	open_rows = [r for r in rows if r["remaining_hours"] > 0]
	out = {
		"total_hours": flt(sum(r["total_hours"] for r in rows), 2),
		"delivered_hours": flt(sum(r["delivered_hours"] for r in rows), 2),
		"remaining_hours": flt(sum(r["remaining_hours"] for r in open_rows), 2),
		"monthly_rate": 0,
		"runway_days": None,
		"used_up": False,
		"level": "orange",
	}
	return _with_runway(out, sum(flt(r["monthly_rate"]) for r in open_rows))


@frappe.whitelist()
def get_so_hours_alert(docname: str):
	"""Delivered / remaining hours and runway of the deliverable Sales Orders on this MIS (#1484):
	each SO in rows, all of them added up in total. Nothing for a closed MIS."""
	_require_docname(docname)
	doc = frappe.get_doc("Monthly Implementation Summary", docname)
	doc.check_permission("read")
	if doc.is_closed():
		return {"rows": [], "total": None}
	so_rows = [
		r for r in (doc.sales_order_status_information or [])
		if r.sales_order and r.status in ("To Deliver", "To Deliver and Bill")
	]
	if not so_rows:
		return {"rows": [], "total": None}
	so_dates = dict(
		frappe.get_all(
			"Sales Order",
			filters={"name": ["in", [r.sales_order for r in so_rows]]},
			fields=["name", "transaction_date"],
			as_list=True,
		)
	)
	rows = []
	for r in so_rows:
		row = so_hours_runway(r.total_hrs, r.delivered_total_hrs, so_dates.get(r.sales_order))
		row.update(sales_order=r.sales_order, so_title=r.so_title or "", project=r.project or "")
		rows.append(row)
	return {"rows": rows, "total": so_hours_total(rows)}
