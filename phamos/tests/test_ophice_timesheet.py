# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The fitting timesheet where I stand on the Ophice map (phamos/phamos#2493)."""

import json
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import ophice, ophice_timesheet, personal_timer
from phamos.api import ophice_access as access
from phamos.api import ophice_spaces as spaces
from phamos.ophice.doctype.ophice_space.test_ophice_space import _make_user
from phamos.phamos.doctype.stakeholder_meeting.test_stakeholder_meeting import make_implementation
from phamos.tests.test_ophice_access import _make_customer
from phamos.tests.test_personal_checkin import _ensure_employee

OWNER = "ophice-ts-owner@example.com"
PLAIN = "ophice-ts-plain@example.com"
EDITOR = "ophice-ts-editor@example.com"
NO_EMPLOYEE = "ophice-ts-noemployee@example.com"
CUSTOMER = "ophice-ts-customer@example.com"
URL = "https://meet.systemli.org/TimesheetRoom"


class OphiceTimesheetTestCase(FrappeTestCase):
	def setUp(self):
		for target in ("frappe.db.commit", "frappe.publish_realtime"):
			patcher = patch(target)
			patcher.start()
			self.addCleanup(patcher.stop)
		frappe.set_user("Administrator")
		frappe.db.delete(ophice.AREA_DOCTYPE)
		frappe.db.delete(spaces.OWNER_DOCTYPE)
		frappe.db.delete(spaces.SPACE_DOCTYPE)
		frappe.db.set_default(ophice.GRID_KEY, json.dumps({"cols": 40, "rows": 25}))
		for user in (OWNER, PLAIN, NO_EMPLOYEE):
			_make_user(user)
		_make_user(EDITOR, roles=("Employee", ophice.MAP_EDITOR_ROLE))
		_make_customer(CUSTOMER)
		self.employee = {user: _ensure_employee(user) for user in (OWNER, PLAIN, EDITOR)}
		self.implementation = make_implementation().name
		self.of_area, self.of_space = self._project("OTS Area"), self._project("OTS Space")
		self.space = spaces.save_space("Accounting", "Office", 0, 0, 20, 25, owners=json.dumps([OWNER]))
		self.customer_space = spaces.save_space(
			"Customer", "Implementation", 20, 0, 20, 25, link_name=self.implementation, owners=json.dumps([OWNER])
		)
		self.area = ophice.save_area("Books", URL, 2, 2, 4, 4)
		self.customer_area = ophice.save_area("Customer room", URL + "2", 22, 2, 4, 4)
		access.clear_cache()

	def tearDown(self):
		frappe.set_user("Administrator")
		access.clear_cache()
		frappe.db.rollback()

	def _project(self, title, implementation=None, status="Open"):
		return (
			frappe.get_doc(
				{"doctype": "Project", "project_name": title, "status": status, "custom_implementation": implementation}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def _set(self, doctype, name, project):
		frappe.db.set_value(doctype, name, ophice_timesheet.FIELD, project)

	def _fitting(self, user=PLAIN, **place):
		frappe.set_user(user)
		found = ophice_timesheet.project_of_place(**place)
		return found and found["fitting"] and found["fitting"]["project"]

	def _booked(self, project, user=PLAIN):
		doc = frappe.get_doc({"doctype": "Timesheet Record", "employee": self.employee[user], "project": project})
		doc.name = frappe.generate_hash(length=10)
		doc.db_insert()

	# where the project comes from

	def test_the_areas_project_goes_before_its_spaces_and_that_before_my_last_one(self):
		mine = self._project("OTS Mine")
		self.assertIsNone(self._fitting(area=self.area))
		self.assertEqual(self._fitting(area=self.area, last=mine), mine)
		self._set(spaces.SPACE_DOCTYPE, self.space, self.of_space)
		self.assertEqual(self._fitting(area=self.area, last=mine), self.of_space)
		self._set(ophice.AREA_DOCTYPE, self.area, self.of_area)
		self.assertEqual(self._fitting(area=self.area, last=mine), self.of_area)
		self.assertEqual(self._fitting(space=self.space), self.of_space, "on the open floor: the space's")

	def test_an_implementation_space_offers_the_implementations_project(self):
		mine = self._project("OTS Mine")
		self.assertIsNone(self._fitting(area=self.customer_area))
		first = self._project("OTS Implementation", self.implementation)
		self._project("OTS Implementation, done", self.implementation, status="Completed")
		self.assertEqual(self._fitting(area=self.customer_area, last=mine), first)
		self.assertEqual(self._fitting(space=self.customer_space), first)
		self._set(spaces.SPACE_DOCTYPE, self.customer_space, self.of_space)
		self.assertEqual(self._fitting(area=self.customer_area), self.of_space, "what is set goes first")

	def test_of_several_projects_of_an_implementation_the_one_i_booked_on_last(self):
		first, second = (self._project(f"OTS Implementation {i}", self.implementation) for i in (1, 2))
		self.assertIsNone(self._fitting(space=self.customer_space), "never booked there: no guess")
		self._booked(first)
		self._booked(second, user=OWNER)
		self.assertEqual(self._fitting(space=self.customer_space), first)
		self.assertEqual(self._fitting(user=OWNER, space=self.customer_space), second)

	def test_a_closed_project_is_never_offered(self):
		self._set(ophice.AREA_DOCTYPE, self.area, self.of_area)
		self._set(spaces.SPACE_DOCTYPE, self.space, self.of_space)
		frappe.db.set_value("Project", self.of_area, "status", "Completed")
		self.assertEqual(self._fitting(area=self.area), self.of_space)
		frappe.db.set_value("Project", self.of_space, "status", "Cancelled")
		self.assertIsNone(self._fitting(area=self.area, last=self.of_space))
		# The dialog still says what is set.
		own = ophice_timesheet.project_of_place(area=self.area)["own"]
		self.assertEqual(own, {"project": self.of_area, "project_name": "OTS Area"})

	def test_nowhere_and_gone_places_offer_nothing(self):
		self.assertIsNone(self._fitting())
		self.assertIsNone(self._fitting(area="gone", space="gone", last="gone"))

	# who gets it

	def test_only_people_who_see_projects_get_a_name(self):
		self._set(ophice.AREA_DOCTYPE, self.area, self.of_area)
		frappe.set_user(NO_EMPLOYEE)
		self.assertIsNone(ophice_timesheet.project_of_place(area=self.area))
		self.assertEqual(ophice_timesheet.find_projects("OTS"), [])
		frappe.set_user(PLAIN)
		self.assertIn(self.of_area, [row.name for row in ophice_timesheet.find_projects("OTS")])
		for user in ("Guest", CUSTOMER):
			frappe.set_user(user)
			for function, *args in (
				(ophice_timesheet.project_of_place, self.area),
				(ophice_timesheet.find_projects, "OTS"),
				(ophice_timesheet.set_space_project, self.space, ""),
			):
				with self.subTest(user=user, function=function.__name__):
					self.assertRaises(frappe.PermissionError, function, *args)

	def test_an_area_closed_to_me_says_nothing(self):
		self._set(ophice.AREA_DOCTYPE, self.area, self.of_area)
		frappe.db.set_value(ophice.AREA_DOCTYPE, self.area, "who_may_enter", access.SPACE_PEOPLE)
		access.clear_cache()
		frappe.set_user(PLAIN)
		self.assertIsNone(ophice_timesheet.project_of_place(area=self.area))
		self.assertEqual(self._fitting(user=OWNER, area=self.area), self.of_area)

	def test_the_map_itself_never_carries_a_project(self):
		self._set(ophice.AREA_DOCTYPE, self.area, self.of_area)
		self._set(spaces.SPACE_DOCTYPE, self.space, self.of_space)
		sent = frappe.as_json(
			[ophice._public_areas(PLAIN), ophice._public_areas("guest:x"), spaces.public_spaces(), spaces.far_summary()]
		)
		self.assertNotIn(ophice_timesheet.FIELD, sent)
		for project in (self.of_area, self.of_space):
			self.assertNotIn(project, sent)

	# setting it

	def _save(self, user, **values):
		frappe.set_user(user)
		ophice.save_area("Books", URL, 2, 2, 4, 4, name=self.area, **values)
		return frappe.db.get_value(ophice.AREA_DOCTYPE, self.area, ophice_timesheet.FIELD)

	def test_whoever_may_edit_the_area_sets_its_project(self):
		self.assertEqual(self._save(OWNER, timesheet_project=self.of_area), self.of_area)
		self.assertEqual(self._save(OWNER), self.of_area, "not sent (moved on the map): it stays")
		self.assertRaises(frappe.PermissionError, self._save, PLAIN, timesheet_project=self.of_space)
		self.assertIsNone(self._save(EDITOR, timesheet_project=""))
		frappe.set_user(EDITOR)
		new = ophice.save_area("Fresh", URL + "3", 10, 10, 4, 4, timesheet_project=self.of_space)
		self.assertEqual(self._fitting(area=new), self.of_space)

	def test_only_an_open_project_can_be_set_but_one_closed_since_stays(self):
		done = self._project("OTS Done", status="Completed")
		self.assertRaises(frappe.ValidationError, self._save, OWNER, timesheet_project=done)
		self.assertRaises(frappe.ValidationError, self._save, OWNER, timesheet_project="gone")
		self._set(ophice.AREA_DOCTYPE, self.area, done)
		self.assertEqual(self._save(OWNER, timesheet_project=done), done)

	def test_someone_who_may_not_enter_the_area_cannot_change_its_project_unseen(self):
		self._set(ophice.AREA_DOCTYPE, self.area, self.of_area)
		frappe.db.set_value(ophice.AREA_DOCTYPE, self.area, "who_may_enter", access.SPACE_PEOPLE)
		access.clear_cache()
		self.assertEqual(self._save(EDITOR, timesheet_project=""), self.of_area)

	def test_without_an_employee_a_map_editor_changes_no_project(self):
		self._set(ophice.AREA_DOCTYPE, self.area, self.of_area)
		_make_user(NO_EMPLOYEE, roles=("Employee", ophice.MAP_EDITOR_ROLE))
		self.assertRaises(frappe.PermissionError, self._save, NO_EMPLOYEE, timesheet_project="")
		self.assertEqual(self._save(NO_EMPLOYEE), self.of_area)

	def test_owners_and_map_editors_set_the_spaces_project(self):
		def stored():
			return frappe.db.get_value(spaces.SPACE_DOCTYPE, self.space, ophice_timesheet.FIELD)

		frappe.set_user(PLAIN)
		self.assertRaises(frappe.PermissionError, ophice_timesheet.set_space_project, self.space, self.of_space)
		frappe.set_user(OWNER)
		ophice_timesheet.set_space_project(self.space, self.of_space)
		self.assertEqual(stored(), self.of_space)
		self.assertRaises(frappe.ValidationError, ophice_timesheet.set_space_project, self.space, "gone")
		self.assertRaises(frappe.ValidationError, ophice_timesheet.set_space_project, "gone", self.of_space)
		frappe.set_user(EDITOR)
		# The space's own dialog knows nothing of the project and must not drop it.
		spaces.save_space("Accounting 2", "Office", 0, 0, 20, 25, name=self.space)
		self.assertEqual(stored(), self.of_space)
		ophice_timesheet.set_space_project(self.space, "")
		self.assertIsNone(stored())

	def test_the_offered_project_is_one_the_timer_takes(self):
		"""The start form's own list and the offer follow the same rule: open projects."""
		self._set(ophice.AREA_DOCTYPE, self.area, self.of_area)
		offered = self._fitting(area=self.area)
		self.assertIn(offered, [row.name for row in personal_timer.search_timer_projects("OTS")])
