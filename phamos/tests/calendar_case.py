# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Made-up colleagues with calendars in the fake SOGo, for the tests about other people's calendars
(#2480, #2481). Nothing here reaches the real mail server and nothing is committed."""

from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import calendar_access as access
from phamos.mailcow_integration.caldav import slot_cache
from phamos.tests.fake_sogo import FakeSogo, ics


ANNA, BEN, CARLA = (f"cal-access-{name}@example.com" for name in ("anna", "ben", "carla"))
DILAN = "cal-access-dilan@example.com"  # works here, but has not connected a calendar
PEOPLE = (ANNA, BEN, CARLA, DILAN)
WEEK = ("2026-12-07T00:00:00+00:00", "2026-12-14T00:00:00+00:00")
CALDAV = "phamos.mailcow_integration.caldav"
IN_FULL = ["PublicViewer", "ConfidentialDAndTViewer", "PrivateDAndTViewer"]
BUSY = ["PublicDAndTViewer", "ConfidentialDAndTViewer", "PrivateDAndTViewer"]


def _ensure_person(email):
	if not frappe.db.exists("User", email):
		name = email.split("@")[0].rpartition("-")[2].title()
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": name,
				"last_name": "Access",
				"send_welcome_email": 0,
			}
		).insert(ignore_permissions=True)
		frappe.get_doc("User", email).add_roles("Employee")
	if not frappe.db.exists("Employee", {"user_id": email}):
		employee = frappe.get_doc(
			{"doctype": "Employee", "first_name": email, "user_id": email, "status": "Active"}
		)
		# only the link between user and employee matters here
		employee.name = f"TEST-{email}"
		employee.db_insert()


def _connect(email):
	frappe.db.delete(access.CONNECTION, {"user": email})
	frappe.get_doc({"doctype": access.CONNECTION, "user": email, "dav_password": f"pw-{email}"}).insert(
		ignore_permissions=True
	)


class CalendarCase(FrappeTestCase):
	"""Anna, Ben and Carla have a connected calendar, Dilan has none. Ben has an appointment of every
	class. Nobody shares anything, the switch for colleagues' calendars is on."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		# once for all tests, making users is slow; FrappeTestCase rolls the class back at the end
		for person in PEOPLE:
			_ensure_person(person)

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("before_test")
		# on a site with real people nobody but the four counts, and no saved login is read
		frappe.db.delete(access.CONNECTION)
		frappe.db.delete(access.SHARE)
		frappe.db.delete(access.REQUEST)
		self.sogo = FakeSogo().start()
		self.addCleanup(self.sogo.stop)
		for person in PEOPLE:
			self.sogo.add_user(person, f"pw-{person}")
			if person != DILAN:
				_connect(person)
		for klass in ("PUBLIC", "CONFIDENTIAL", "PRIVATE"):
			self._appointment(
				BEN, klass, f"{klass} title", f"CLASS:{klass}", "LOCATION:Room 1", "DESCRIPTION:Notes"
			)
		settings = SimpleNamespace(base_url=self.sogo.url)
		for patcher in (
			patch(f"{CALDAV}.sync_event.settings", lambda: settings),
			patch(f"{CALDAV}.sharing.settings", lambda: settings),
			patch(f"{CALDAV}.read_many.settings", lambda: settings),
			patch.object(access, "_sogo_url", lambda mailbox: f"{self.sogo.url}/{mailbox}"),
		):
			patcher.start()
			self.addCleanup(patcher.stop)
		self._switch(1)
		self._forget()
		self.addCleanup(self._forget)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="before_test")
		frappe.clear_document_cache("Mailcow Settings")
		for person in PEOPLE:
			frappe.clear_cache(user=person)  # roles added in a test

	def _forget(self):
		for person in PEOPLE:
			slot_cache.invalidate(person)

	def _switch(self, on):
		frappe.db.set_single_value("Mailcow Settings", "show_colleagues_calendars", on)

	def _appointment(self, owner, uid, title, *lines):
		self.sogo.put(owner, ics(uid, "20261208T080000Z", "20261208T090000Z", title, *lines))

	@contextmanager
	def _as(self, user):
		before = frappe.session.user
		frappe.set_user(user)
		try:
			yield
		finally:
			frappe.set_user(before)

	def _titles(self, viewer=ANNA, calendar=BEN):
		with self._as(viewer):
			return sorted(slot["subject"] or "Busy" for slot in slot_cache.get_slots(calendar, *WEEK))

	def _ask(self, person=ANNA, calendar=BEN, **values):
		with self._as(person):
			access.ask(calendar, **values)
		return frappe.db.get_value(access.REQUEST, {"calendar": calendar, "requested_by": person}, "name")

	def _decide(self, request, decision, person=BEN):
		with self._as(person):
			return access.decide(request, decision)
