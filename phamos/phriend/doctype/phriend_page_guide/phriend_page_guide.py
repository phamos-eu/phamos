# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class PhriendPageGuide(Document):
	"""What a Desk page is, for Phriend's questions; written by phamos.phriend.page_guide."""

	def validate(self):
		self.title = frappe.db.get_value("Page", self.page, "title") or self.page
		# a person changed the text: theirs from now on, and it fits the code as it is
		if not frappe.flags.phriend_writing_guide and not self.is_new() and self.has_value_changed("guide"):
			from phamos.phriend.page_guide import code_hash

			self.reviewed = 1
			self.out_of_date = 0
			self.code_hash = code_hash(self.page)
