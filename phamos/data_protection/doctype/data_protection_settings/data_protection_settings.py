# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Data Protection Settings (#2538): when the scan runs and what it looks for.

The two lists always show what the scan really uses. Emptying one brings back the built-in list.
"""

import re

import frappe
from frappe import _
from frappe.model.document import Document

from phamos.data_protection import scan


class DataProtectionSettings(Document):
	def onload(self):
		# Nothing stored yet: show what the scan uses.
		self.set_lists()

	def validate(self):
		self.set_lists()
		for document_type in scan.lines(self.person_doctypes):
			if not frappe.db.exists("DocType", document_type):
				frappe.throw(_("{0} is not a doctype of this site.").format(frappe.bold(document_type)))
		for word in scan.words(self.field_name_hints):
			if not re.fullmatch(r"[a-z0-9_]{2,}", word):
				frappe.throw(
					_("{0} is not a word the scan can look for. Use letters, digits and underscores.").format(
						frappe.bold(word)
					)
				)

	def set_lists(self):
		self.person_doctypes = "\n".join(
			scan.lines(self.person_doctypes)
			# Of the built-in list, only what this site has: the module must work without HRMS or ERPNext.
			or [name for name in scan.DEFAULT_PERSON_DOCTYPES if frappe.db.exists("DocType", name)]
		)
		self.field_name_hints = ", ".join(scan.words(self.field_name_hints) or scan.DEFAULT_FIELD_NAME_HINTS)
