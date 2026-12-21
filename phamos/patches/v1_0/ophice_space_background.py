# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Backgrounds per space (phamos/phamos#2433): today's single background belongs to "phamos office".

The image and its placement stay where they are (the map draws them as before); the Office space's
record now names the image, so every space has its own background field.
"""

import frappe

from phamos.api import ophice, ophice_spaces


def execute():
	frappe.reload_doc("ophice", "doctype", "ophice_space")
	url = ophice._background().get("url")
	office = ophice_spaces.office()
	if url and office and not frappe.db.get_value(ophice_spaces.SPACE_DOCTYPE, office, "background_image"):
		frappe.db.set_value(ophice_spaces.SPACE_DOCTYPE, office, "background_image", url, update_modified=False)
