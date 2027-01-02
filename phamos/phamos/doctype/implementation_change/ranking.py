# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""The weekly order of an Implementation's work (#2552, part of #2549).

Two orders: the open chapters of an Implementation, and the open GitLab milestones of a chapter.
An order says who wins when work competes. It moves no dates and writes nothing to GitLab.

Each order is an Implementation Change of type Rank: `ranking` holds all names in their new order.
The latest one that applies is the current order; nothing is stored on the chapter. phamos'
order applies at once and waits for the customer's confirmation; a customer proposes one, which
applies when phamos agrees. A disputed order stays until phamos ranks again, like any dispute.

Customers don't see milestones of GitLab projects that are not linked to the Implementation, nor
chapters in CHAPTER_STATUSES_HIDDEN_FROM_CUSTOMERS. They rank what they see; the rest keeps its place.
"""

import json

import frappe
from frappe import _
from frappe.utils import now_datetime

ORDER_TARGETS = ("Implementation", "Implementation Chapter")
RANKED_CHAPTER_STATUSES = ("Draft", "Planned", "In Progress", "Blocked")


def is_order(target_doctype, change_type):
	"""A Rank change of chapters or milestones; a release ranks its features in its own way."""
	return change_type == "Rank" and target_doctype in ORDER_TARGETS


def in_order(names, ranking):
	"""`names` in the order of `ranking`; what it doesn't name yet comes last, as it was."""
	ranked = [name for name in ranking or [] if name in names]
	return ranked + [name for name in names if name not in ranked]


def latest_orders(implementation):
	"""The change that holds each current order: {(target_doctype, target_name): change}."""
	from phamos.phamos.doctype.implementation_change.implementation_change import AWAITING

	latest = {}
	for change in frappe.get_all(
		"Implementation Change",
		filters={
			"implementation": implementation,
			"change_type": "Rank",
			"target_doctype": ["in", ORDER_TARGETS],
			"status": ["in", (AWAITING, "Disputed", "Applied")],
		},
		fields=["name", "target_doctype", "target_name", "status", "proposed_values", "reason", "applied_on"],
		order_by="applied_on desc, creation desc",
	):
		change.ranking = json.loads(change.proposed_values or "{}").get("ranking") or []
		latest.setdefault((change.target_doctype, change.target_name), change)
	return latest


def order_of(implementation, target_doctype, target_name):
	"""The names that can be ranked, in their current order."""
	if target_doctype == "Implementation":
		names = frappe.get_all(
			"Implementation Chapter",
			filters={"implementation": target_name, "status": ["in", RANKED_CHAPTER_STATUSES]},
			pluck="name",
			order_by="planned_start asc, creation asc",
		)
	else:
		names = frappe.get_all(
			"Implementation Chapter Milestone",
			filters={"parent": target_name, "parenttype": "Implementation Chapter"},
			pluck="gitlab_milestone",
			order_by="idx asc",
		)
		closed = frappe.get_all(
			"GitLab Milestones", filters={"name": ["in", names or [""]], "state": "closed"}, pluck="name"
		)
		names = [name for name in names if name not in closed]
	change = latest_orders(implementation).get((target_doctype, target_name))
	return in_order(names, change and change.ranking)


def seen_by_customer(implementation, target_doctype, target_name, names):
	"""The part of `names` a customer sees, in the same order."""
	from phamos.api.implementation_cockpit import CHAPTER_STATUSES_HIDDEN_FROM_CUSTOMERS

	if target_doctype == "Implementation":
		chapters = frappe.get_all(
			"Implementation Chapter", filters={"name": ["in", names or [""]]}, fields=["name", "status"]
		)
		hidden = {c.name for c in chapters if c.status in CHAPTER_STATUSES_HIDDEN_FROM_CUSTOMERS}
		return [name for name in names if name not in hidden]
	if frappe.db.get_value("Implementation Chapter", target_name, "status") in CHAPTER_STATUSES_HIDDEN_FROM_CUSTOMERS:
		return []
	projects = frappe.get_all("GitLab Project", filters={"implementation": implementation}, pluck="name")
	seen = frappe.get_all(
		"GitLab Milestones",
		filters={"name": ["in", names or [""]], "gitlab_project": ["in", projects or [""]]},
		pluck="name",
	)
	return [name for name in names if name in seen]


def with_hidden(current, seen, ranking):
	"""A customer's order of what they see, as a full order: the rest keeps its place."""
	ranked = iter(ranking)
	return [next(ranked) if name in seen else name for name in current]


def validate_order(implementation, target_doctype, target_name, values):
	"""A Rank change lists the same open chapters or milestones as now, in the new order."""
	if (
		target_doctype == "Implementation Chapter"
		and frappe.db.get_value("Implementation Chapter", target_name, "status") not in RANKED_CHAPTER_STATUSES
	):
		frappe.throw(_("Only the milestones of an open chapter are ranked."))
	_require_same_names(
		values.get("ranking") if set(values) == {"ranking"} else None,
		order_of(implementation, target_doctype, target_name),
	)


def _require_same_names(ranking, names):
	# the ranking comes from the client: check its shape before using it
	if (
		not isinstance(ranking, list)
		or not all(isinstance(name, str) for name in ranking)
		or sorted(ranking) != sorted(names)
	):
		frappe.throw(_("The list has changed in the meantime. Reload the page and set the order again."))


def settle_replaced(target_doctype, target_name):
	"""Earlier orders the customer has not confirmed need no answer once a newer one applies."""
	from phamos.phamos.doctype.implementation_change.implementation_change import AWAITING

	for name in frappe.get_all(
		"Implementation Change",
		filters={
			"target_doctype": target_doctype,
			"target_name": target_name,
			"change_type": "Rank",
			"status": ["in", (AWAITING, "Disputed")],
		},
		pluck="name",
	):
		change = frappe.get_doc("Implementation Change", name)
		change.status = "Applied"
		change.decided_on = now_datetime()
		change.decision_reason = _("Replaced by a newer order before the customer confirmed it.")
		change.save(ignore_permissions=True)


@frappe.whitelist()
def save_ranking(implementation, target_doctype, target_name, ranking, reason, stakeholder_meeting=None):
	"""A new order of chapters (target: the Implementation) or of a chapter's milestones.

	From phamos it applies at once and waits for the customer's confirmation, unless nothing the
	customer sees has moved. From a customer it is a proposal. Returns the change's status.
	`stakeholder_meeting`: where phamos and the customer talked about it, kept with the change.
	"""
	from phamos.phamos.doctype.implementation_change.implementation_change import (
		AWAITING,
		OPEN,
		_insert_change,
		_require_reason,
		_side,
		_validate_proposal,
		propose_change,
	)

	side = _side(implementation)
	if target_doctype not in ORDER_TARGETS:
		frappe.throw(_("Only chapters and milestones are ranked here."))
	owner = (
		target_name
		if target_doctype == "Implementation"
		else frappe.db.get_value("Implementation Chapter", target_name, "implementation")
	)
	if owner != implementation:
		frappe.throw(_("The record belongs to another implementation."))
	_require_reason(reason)

	ranking = frappe.parse_json(ranking)
	current = order_of(implementation, target_doctype, target_name)
	seen = seen_by_customer(implementation, target_doctype, target_name, current)
	_require_same_names(ranking, seen if side == "customer" else current)
	if side == "customer":
		ranking = with_hidden(current, seen, ranking)
	if ranking == current:
		frappe.throw(_("The order has not changed."))

	if side == "customer":
		propose_change(
			implementation, target_doctype, "Rank", {"ranking": ranking}, target_name=target_name, reason=reason
		)
		return "Proposed"

	_validate_proposal(implementation, target_doctype, target_name, "Rank", {"ranking": ranking})
	if frappe.db.exists(
		"Implementation Change",
		{
			"target_doctype": target_doctype,
			"target_name": target_name,
			"change_type": "Rank",
			"status": ["in", OPEN],
		},
	):
		frappe.throw(_("A proposal for this is open: agree, reject or withdraw it first."))
	if (
		stakeholder_meeting
		and frappe.db.get_value("Stakeholder Meeting", stakeholder_meeting, "implementation") != implementation
	):
		frappe.throw(_("The meeting belongs to another implementation."))
	settle_replaced(target_doctype, target_name)
	customer_sees_it = seen != seen_by_customer(implementation, target_doctype, target_name, ranking)
	return _insert_change(
		implementation,
		target_doctype,
		target_name,
		"Rank",
		{"ranking": current},
		{"ranking": ranking},
		status=AWAITING if customer_sees_it else "Applied",
		agreed_by_phamos=frappe.session.user,
		applied_on=now_datetime(),
		reason=reason.strip(),
		stakeholder_meeting=stakeholder_meeting,
	).status


# For the cockpit ---------------------------------------------------------------------------------


def order_label(change, chapter_titles):
	"""What an order is about, as the Decisions page names it."""
	if change.target_doctype == "Implementation":
		return _("Order of chapters")
	return _("Order of milestones: {0}").format(chapter_titles.get(change.target_name) or change.target_name)


class OrderRows:
	"""Shows the orders among `changes` as what moved: title, old and new position."""

	def __init__(self, implementation, changes, internal):
		from phamos.api.implementation_cockpit import CHAPTER_STATUSES_HIDDEN_FROM_CUSTOMERS

		self.implementation = implementation
		orders = [c for c in changes if is_order(c.target_doctype, c.change_type)]
		names = {"Implementation": set(), "Implementation Chapter": set()}
		for change in orders:
			for values in (change.old_values, change.proposed_values):
				names[change.target_doctype].update(json.loads(values or "{}").get("ranking") or [])
		targets = {c.target_name for c in orders if c.target_doctype == "Implementation Chapter"}
		chapters = frappe.get_all(
			"Implementation Chapter",
			filters={"name": ["in", list(names["Implementation"] | targets) or [""]]},
			fields=["name", "chapter_title", "status"],
		)
		milestones = frappe.get_all(
			"GitLab Milestones",
			filters={"name": ["in", list(names["Implementation Chapter"]) or [""]]},
			fields=["name", "title", "gitlab_project"],
		)
		if not internal:
			chapters = [c for c in chapters if c.status not in CHAPTER_STATUSES_HIDDEN_FROM_CUSTOMERS]
			projects = frappe.get_all(
				"GitLab Project", filters={"implementation": implementation}, pluck="name"
			)
			milestones = [m for m in milestones if m.gitlab_project in projects]
		self.internal = internal
		self.chapters = {c.name: c.chapter_title or c.name for c in chapters}
		self.milestones = {m.name: m.title or m.name for m in milestones}

	def moves(self, change):
		"""[{field, label, old, new}] for each title whose position changed."""
		titles = self.chapters if change.target_doctype == "Implementation" else self.milestones

		def positions(values):
			ranking = json.loads(values or "{}").get("ranking") or []
			# staff also see a name whose record is gone since; a customer only what they may see
			shown = [name for name in ranking if self.internal or name in titles]
			return {name: index for index, name in enumerate(shown, 1)}

		old, new = positions(change.old_values), positions(change.proposed_values)
		return [
			{"field": name, "label": titles.get(name) or name, "old": old.get(name), "new": position}
			for name, position in new.items()
			if old.get(name) != position
		]

	def hidden(self, change):
		"""Whether the viewer, a customer, must not learn of this order."""
		if self.internal:
			return False
		if change.target_doctype == "Implementation Chapter" and change.target_name not in self.chapters:
			return True
		return not self.moves(change)
