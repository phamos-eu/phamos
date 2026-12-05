# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Helpers shared by test modules."""

from contextlib import contextmanager
from unittest.mock import patch

import frappe


@contextmanager
def without_raven_bots():
	"""As if the site had no Raven Bot (e.g. renamed away), without touching one; creating a bot fails
	(#2310, #2312)."""
	real_exists, real_get_doc, real_new_doc = frappe.db.exists, frappe.get_doc, frappe.new_doc

	def exists(*args, **kwargs):
		dt = args[0] if args else kwargs.get("dt")
		if isinstance(dt, dict):  # exists({"doctype": ..., filters})
			dt = dt.get("doctype")
		return None if dt == "Raven Bot" else real_exists(*args, **kwargs)

	def new_bot(args, kwargs):
		"""A new Raven Bot: get_doc({...}), get_doc("Raven Bot") or get_doc(doctype="Raven Bot") without a name;
		loading an existing one (with its name) is fine."""
		if args and isinstance(args[0], dict):
			return args[0].get("doctype") == "Raven Bot"
		doctype = args[0] if args else kwargs.get("doctype")
		name = args[1] if len(args) > 1 else kwargs.get("name")
		return doctype == "Raven Bot" and not name

	def get_doc(*args, **kwargs):
		if new_bot(args, kwargs):
			raise AssertionError("setup created a Raven Bot")
		return real_get_doc(*args, **kwargs)

	def new_doc(*args, **kwargs):
		if (args[0] if args else kwargs.get("doctype")) == "Raven Bot":
			raise AssertionError("setup created a Raven Bot")
		return real_new_doc(*args, **kwargs)

	with patch.object(frappe.db, "exists", exists), patch("frappe.get_doc", get_doc), \
		patch("frappe.new_doc", new_doc):
		yield
