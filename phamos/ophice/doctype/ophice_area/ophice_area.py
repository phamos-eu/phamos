# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""A space of the Ophice map (phamos/phamos#2060). Logic lives in phamos.api.ophice."""

import frappe
from frappe import _
from frappe.model.document import Document


class OphiceArea(Document):
	# The Raven hook asks a cached set of the channels spaces show (ophice_channel): every change
	# to a space, from the map or the Desk, clears it.
	def on_update(self):
		from phamos.api.ophice_access import clear_cache
		from phamos.api.ophice_channel import clear_space_channels

		clear_space_channels()
		clear_cache()

	def on_trash(self):
		from phamos.api.ophice_access import clear_cache
		from phamos.api.ophice_channel import clear_space_channels

		clear_space_channels()
		clear_cache()

	def validate(self):
		# Who may enter (#2442): also from the Desk, a known choice; roles only for "Selected roles".
		from phamos.api import ophice_access

		self.who_may_enter = self.who_may_enter or ophice_access.EVERYONE
		if self.who_may_enter not in ophice_access.WHO_MAY_ENTER:
			frappe.throw(_("Unknown choice for who may enter."))
		if self.who_may_enter != ophice_access.ROLES:
			self.set(ophice_access.ROLE_FIELD, [])
		elif not self.get(ophice_access.ROLE_FIELD):
			frappe.throw(_("Pick at least one role that may enter."))
		else:
			# Not "All" and the like: they would open the area to customers too.
			ophice_access.check_roles([r.role for r in self.get(ophice_access.ROLE_FIELD)])
		# An area lies inside its space (#2436).
		from phamos.api.ophice_spaces import validate_area

		validate_area(self)
		# Every page in the space loads https://<jitsi_domain>/external_api.js into the site's own
		# origin. The API only accepts trusted servers; this keeps an edit in Desk to the same list
		# (review of the release).
		if not self.jitsi_domain:
			return
		from phamos.api.ophice import _allowed_jitsi_domains

		if self.jitsi_domain.strip().lower() not in _allowed_jitsi_domains():
			frappe.throw(
				_("Only meetings on {0} can be used here.").format(", ".join(sorted(_allowed_jitsi_domains())))
			)
