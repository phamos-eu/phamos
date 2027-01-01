# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Ask for more room (phamos/phamos#2438): owners ask, Map Editors approve or decline."""

import json
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import ophice
from phamos.api import ophice_space_requests as requests
from phamos.api import ophice_spaces as spaces
from phamos.ophice.doctype.ophice_space.test_ophice_space import _make_user

OWNER = "ophice-room-owner@example.com"
OTHER = "ophice-room-other@example.com"
EDITORS = ("ophice-room-editor1@example.com", "ophice-room-editor2@example.com")


class OphiceSpaceRequestTestCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.delete(ophice.AREA_DOCTYPE)
		frappe.db.delete(spaces.OWNER_DOCTYPE)
		frappe.db.delete(spaces.SPACE_DOCTYPE)
		frappe.db.delete(requests.REQUEST_DOCTYPE)
		frappe.db.set_default(ophice.GRID_KEY, json.dumps({"cols": 60, "rows": 40}))
		self.realtime = patch.object(ophice.frappe, "publish_realtime")
		self.realtime.start()
		_make_user(OWNER)
		_make_user(OTHER)
		for editor in EDITORS:
			_make_user(editor, roles=("Employee", ophice.MAP_EDITOR_ROLE))
		self.space = spaces.save_space("Mine", "Personal", 0, 0, 10, 8, owners=json.dumps([OWNER]))
		spaces.save_space("Neighbour", "Personal", 0, 8, 10, 8, owners=json.dumps([OTHER]))

	def tearDown(self):
		self.realtime.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _todos(self, request, status="Open"):
		return frappe.get_all(
			"ToDo",
			filters={"reference_type": requests.REQUEST_DOCTYPE, "reference_name": request, "status": status},
			pluck="allocated_to",
		)

	def _ask(self, width=16, height=8, reason="Two more desks"):
		frappe.set_user(OWNER)
		name = requests.ask_for_room(self.space, width, height, reason)
		frappe.set_user(EDITORS[0])
		return name

	def test_only_owners_can_ask(self):
		frappe.set_user(OTHER)
		with self.assertRaises(frappe.PermissionError):
			requests.ask_for_room(self.space, 16, 8)
		frappe.set_user(OWNER)
		with self.assertRaises(frappe.ValidationError):
			requests.ask_for_room(self.space, 8, 8)  # smaller is not more room
		requests.ask_for_room(self.space, 16, 8)
		with self.assertRaises(frappe.ValidationError):
			requests.ask_for_room(self.space, 20, 8)  # one open request per space
		self.assertEqual([r["width"] for r in requests.room_requests(self.space)], [16])
		frappe.set_user(OTHER)
		self.assertEqual(requests.room_requests(), [])

	def test_approving_locks_the_land_before_reading_the_space(self):
		# A move saved while the approval waits for the lock must survive it: the space is read after.
		name = self._ask()

		def moved_meanwhile():
			frappe.db.set_value(spaces.SPACE_DOCTYPE, self.space, "y", 20)

		with patch.object(spaces, "_lock_land", side_effect=moved_meanwhile):
			requests.decide_room_request(name, 1)
		self.assertEqual(
			frappe.db.get_value(spaces.SPACE_DOCTYPE, self.space, ["y", "width"]), (20, 16)
		)

	def test_a_request_gives_every_map_editor_one_todo(self):
		name = self._ask()
		todos = self._todos(name)
		self.assertEqual(sorted(todos), sorted(spaces.map_editors()))
		self.assertTrue(set(EDITORS) <= set(todos))

	def test_approving_grows_the_space_closes_todos_and_tells_the_owner(self):
		name = self._ask()
		with self.assertRaises(frappe.PermissionError):
			frappe.set_user(OWNER)
			requests.decide_room_request(name, 1)
		frappe.set_user(EDITORS[0])
		self.assertEqual(requests.decide_room_request(name, 1), "Approved")
		self.assertEqual(frappe.db.get_value(spaces.SPACE_DOCTYPE, self.space, ["width", "height"]), (16, 8))
		self.assertEqual(self._todos(name), [])
		self.assertEqual(len(self._todos(name, "Closed")), len(spaces.map_editors()))
		self.assertTrue(
			frappe.db.exists("Notification Log", {"for_user": OWNER, "document_name": name, "document_type": requests.REQUEST_DOCTYPE})
		)
		with self.assertRaises(frappe.ValidationError):
			requests.decide_room_request(name, 0, "Too late")

	def test_declining_keeps_the_size_with_a_reason(self):
		name = self._ask()
		with self.assertRaises(frappe.ValidationError):
			requests.decide_room_request(name, 0)
		requests.decide_room_request(name, 0, "No free land this quarter")
		self.assertEqual(frappe.db.get_value(spaces.SPACE_DOCTYPE, self.space, ["width", "height"]), (10, 8))
		request = frappe.get_doc(requests.REQUEST_DOCTYPE, name)
		self.assertEqual((request.status, request.decision_reason), ("Declined", "No free land this quarter"))
		self.assertEqual(self._todos(name), [])
		subject = frappe.db.get_value("Notification Log", {"for_user": OWNER, "document_name": name}, "subject")
		self.assertIn("No free land this quarter", subject)

	def test_approving_onto_taken_land_is_refused(self):
		name = self._ask(width=10, height=12)  # would run into the neighbour below
		with self.assertRaisesRegex(frappe.ValidationError, "Move the space or grow the map first"):
			requests.decide_room_request(name, 1)
		self.assertEqual(frappe.db.get_value(requests.REQUEST_DOCTYPE, name, "status"), "Open")
		self.assertEqual(len(self._todos(name)), len(spaces.map_editors()))

	def test_no_request_without_a_map_editor_to_decide(self):
		frappe.set_user(OWNER)
		with patch.object(spaces, "map_editors", return_value=[]):
			with self.assertRaises(frappe.ValidationError):
				requests.ask_for_room(self.space, 16, 8)
		self.assertEqual(requests.room_requests(), [])

	def test_deleting_a_space_ends_its_requests(self):
		decided = self._ask()
		requests.decide_room_request(decided, 0, "Not now")
		frappe.set_user(OWNER)
		open_one = requests.ask_for_room(self.space, 12, 8)
		frappe.set_user("Administrator")
		spaces.delete_space(self.space)
		self.assertFalse(frappe.db.exists(requests.REQUEST_DOCTYPE, {"space": self.space}))
		self.assertEqual(self._todos(open_one), [])
		subjects = frappe.get_all("Notification Log", filters={"for_user": OWNER}, pluck="subject")
		self.assertTrue(any("the space was removed" in s for s in subjects))

	def test_approving_never_shrinks_a_space_grown_since(self):
		name = self._ask(width=12, height=8)
		frappe.set_user("Administrator")
		spaces.save_space("Mine", "Personal", 0, 0, 14, 8, owners=json.dumps([OWNER]), name=self.space)
		frappe.set_user(EDITORS[0])
		requests.decide_room_request(name, 1)
		self.assertEqual(frappe.db.get_value(spaces.SPACE_DOCTYPE, self.space, ["width", "height"]), (14, 8))
