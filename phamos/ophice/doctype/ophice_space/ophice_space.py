# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""A space of the Ophice map: land with owners (phamos/phamos#2436). Logic lives in
phamos.api.ophice_spaces."""

from frappe.model.document import Document


class OphiceSpace(Document):
	# The linked doctype follows the type. On insert Frappe checks links even before
	# before_insert, so the map API and the form script (ophice_space.js) set it too.
	def before_validate(self):
		from phamos.api.ophice_spaces import LINKED_TYPES

		self.link_doctype = LINKED_TYPES.get(self.space_type)
		if not self.link_doctype:
			self.link_name = None

	def validate(self):
		from phamos.api.ophice_spaces import validate_space

		validate_space(self)

	def on_update(self):
		from phamos.api.ophice_access import clear_cache
		from phamos.api.ophice_fog import on_space_saved
		from phamos.api.ophice_spaces import publish

		# Owners decide who may enter "This space's people" areas (#2442).
		clear_cache()
		# A new space starts in fog (#2487).
		on_space_saved(self)
		publish()

	def on_trash(self):
		from phamos.api.ophice_space_requests import on_space_trash

		# Requests for more room (#2438) link here: handled before Frappe checks the links.
		on_space_trash(self)

	def after_delete(self):
		from phamos.api.ophice_spaces import publish

		# Only now: in on_trash the space would still be in the list sent to every map.
		publish()
