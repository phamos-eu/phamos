# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The far level and backgrounds per space (phamos/phamos#2433)."""

import json
from io import BytesIO
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import ophice
from phamos.api import ophice_spaces as spaces
from phamos.ophice.doctype.ophice_space.test_ophice_space import _make_user

OWNER = "ophice-bg-owner@example.com"
OTHER = "ophice-bg-other@example.com"


def _png():
	from PIL import Image

	buffer = BytesIO()
	Image.new("RGB", (4, 4), "blue").save(buffer, format="PNG")
	return buffer.getvalue()


class _Upload:
	def __init__(self, content):
		self.stream = BytesIO(content)
		self.filename = "garden.png"


class OphiceSpaceBackgroundTestCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		# Never "replace" the site's real background: replacing deletes the previous File (see
		# OphiceBackgroundTestCase).
		frappe.db.set_default(ophice.BACKGROUND_KEY, "")
		frappe.db.delete(ophice.AREA_DOCTYPE)
		frappe.db.delete(spaces.OWNER_DOCTYPE)
		frappe.db.delete(spaces.SPACE_DOCTYPE)
		frappe.db.set_default(ophice.GRID_KEY, json.dumps({"cols": 60, "rows": 40}))
		self.realtime = patch.object(ophice.frappe, "publish_realtime")
		self.realtime.start()
		_make_user(OWNER)
		_make_user(OTHER)
		self.office = spaces.save_space(spaces.OFFICE_NAME, "Office", 0, 0, 30, 20)
		self.mine = spaces.save_space("Garden team", "Personal", 30, 0, 20, 15, owners=json.dumps([OWNER]))

	def tearDown(self):
		self.realtime.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _upload(self, space):
		with patch.object(frappe, "request", frappe._dict(files={"file": _Upload(_png())})):
			return spaces.upload_space_background(space)

	def test_patch_moves_todays_background_to_the_office(self):
		from phamos.patches.v1_0 import ophice_space_background

		frappe.db.set_default(ophice.BACKGROUND_KEY, json.dumps({"url": "/files/old-map.png", "file": "x", "ratio": 1.5}))
		ophice_space_background.execute()
		self.assertEqual(frappe.db.get_value(spaces.SPACE_DOCTYPE, self.office, "background_image"), "/files/old-map.png")
		self.assertFalse(frappe.db.get_value(spaces.SPACE_DOCTYPE, self.mine, "background_image"))
		# The map's own image and placement stay where they were: it looks as before.
		self.assertEqual(ophice._background()["url"], "/files/old-map.png")

	def test_owner_sets_a_background_that_fills_only_their_space(self):
		frappe.set_user(OWNER)
		url = self._upload(self.mine)["url"]
		shown = {s["name"]: s["background_image"] for s in spaces.public_spaces()}
		self.assertEqual(shown, {self.office: "", self.mine: url})
		spaces.remove_space_background(self.mine)
		self.assertFalse(frappe.db.exists("File", {"file_url": url}))
		self.assertEqual({s["background_image"] for s in spaces.public_spaces()}, {""})

	def test_only_owners_change_a_background_and_the_office_keeps_the_maps(self):
		frappe.set_user(OTHER)
		with self.assertRaises(frappe.PermissionError):
			self._upload(self.mine)
		frappe.set_user("Administrator")
		with self.assertRaisesRegex(frappe.ValidationError, "map's background"):
			self._upload(self.office)

	def test_removing_keeps_other_files_with_the_same_image(self):
		"""Review B1: Frappe shares one URL between Files with the same content."""
		frappe.set_user(OWNER)
		url = self._upload(self.mine)["url"]
		frappe.set_user("Administrator")
		other = frappe.get_doc({"doctype": "File", "file_name": "same.png", "content": _png(), "is_private": 0}).insert(ignore_permissions=True)
		self.assertEqual(other.file_url, url)
		frappe.set_user(OWNER)
		spaces.remove_space_background(self.mine)
		self.assertTrue(frappe.db.exists("File", other.name))

	def test_only_a_public_file_of_the_site(self):
		"""Review S1: no outside links (they would tell a stranger who opens the map)."""
		doc = frappe.get_doc(spaces.SPACE_DOCTYPE, self.mine)
		doc.background_image = "https://tracker.example.com/pixel.png"
		with self.assertRaisesRegex(frappe.ValidationError, "uploaded public file"):
			doc.save()

	def test_far_summary_has_name_owners_and_people(self):
		frappe.set_user(OTHER)
		online = [{"user": OWNER, "x": 31.0, "y": 2.0}, {"user": OTHER, "x": 35.5, "y": 10.0}, {"user": "x@example.com", "x": 5.0, "y": 5.0}]
		with patch.object(ophice, "_online", return_value=online), patch.object(ophice, "_dummies", return_value=[]):
			summary = {s["space_name"]: s for s in spaces.far_summary()}
		self.assertEqual(summary["Garden team"]["people"], 2)
		self.assertEqual(summary["Garden team"]["owners"], [frappe.db.get_value("User", OWNER, "full_name")])
		self.assertEqual(summary[spaces.OFFICE_NAME]["people"], 1)
		self.assertNotIn("areas", summary["Garden team"])
