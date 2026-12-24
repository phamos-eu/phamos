# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Creating, changing and deleting appointments (#2483): `phamos.api.shared_calendar` against the fake
SOGo. The rule behind most tests: whatever goes wrong, nothing is lost or sent unasked."""

import re
import uuid
from datetime import date, datetime, timezone
from unittest.mock import patch

import frappe
import pytz

from phamos.api import calendar_access, shared_calendar
from phamos.mailcow_integration.caldav import ics_change, sync_event
from phamos.mailcow_integration.caldav.client import AppointmentChanged, CalendarUnavailable
from phamos.tests.fake_sogo import ics
from phamos.tests.test_shared_calendar import ME, OTHER, CalendarTestCase, _ensure_user


THIRD = "cal-third@example.com"
START, END = "2026-12-08 09:00:00", "2026-12-08 10:00:00"
LATER = {"start": "2026-12-09 14:00:00", "end": "2026-12-09 15:30:00", "all_day": 0}
# As a phone writes it: its own time zone, an alarm with a text of its own, unknown and folded lines
FROM_PHONE = "\r\n".join(
	[
		"BEGIN:VCALENDAR",
		"VERSION:2.0",
		"PRODID:-//Phone//EN",
		"X-WR-CALNAME:Mine",
		"BEGIN:VEVENT",
		"UID:phone-1",
		"DTSTAMP:20260101T000000Z",
		"DTSTART;TZID=America/New_York:20261208T030000",
		"DTEND;TZID=America/New_York:20261208T040000",
		"SUMMARY:Lunch",
		"DESCRIPTION:A long text that the phone has folded because it is longer than",
		"  seventy-five bytes",
		'X-PHONE-COLOR;X-A="b:c":red',
		"SEQUENCE:4",
		"BEGIN:VALARM",
		"ACTION:DISPLAY",
		"DESCRIPTION:Reminder",
		"TRIGGER:-PT15M",
		"END:VALARM",
		"END:VEVENT",
		"END:VCALENDAR",
		"",
	]
)


def _people(*users):
	return [frappe._dict(calendar=user, full_name=user, connected=True) for user in users]


class TestCalendarEdit(CalendarTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		_ensure_user(THIRD)
		frappe.set_user(ME)
		patcher = patch.object(calendar_access, "_colleagues", lambda *_args: _people(OTHER, THIRD))
		patcher.start()
		self.addCleanup(patcher.stop)

	# --- helpers ------------------------------------------------------------------------------

	def _create(self, key=None, attendees=None, notify=0, **values):
		values = {"title": "New", "start": START, "end": END, **values}
		return shared_calendar.create_appointment(key or str(uuid.uuid4()), values, attendees, notify)

	def _entry(self, title=None):
		entries = self._calendar(refresh=1)["entries"]
		return next(e for e in entries if title is None or e["title"] == title)

	def _change(self, entry, notify=0, **changes):
		return shared_calendar.change_appointment(
			entry["uid"], entry["start"], changes, entry["etag"], notify
		)

	def _delete(self, entry, notify=0):
		return shared_calendar.delete_appointment(entry["uid"], entry["start"], entry["etag"], notify)

	def _file(self, uid, owner=ME):
		return self.sogo.calendars[owner][uid]

	def _phone(self, text=FROM_PHONE, **file):
		self.sogo.put(ME, text, **file)
		return self._entry()

	def _writes(self):
		return [method for method, _path in self.sogo.requests if method in ("PUT", "DELETE")]

	def _assert_refused(self, entry):
		before = dict(self.sogo.calendars[ME])
		for call in (self._change, self._delete):
			with self.assertRaises(frappe.PermissionError):
				call(entry, **({"title": "Mine now"} if call == self._change else {}))
		self.assertEqual(self.sogo.calendars[ME], before)

	# --- create -------------------------------------------------------------------------------

	def test_a_new_appointment_is_a_private_event_and_in_sogo(self):
		key = str(uuid.uuid4())
		answer = self._create(key, title=" New \n one", location="Room 2", description="Line 1\n1 < 2 & <b>")
		self.assertEqual(answer, {"id": f"{key}:{START}", "error": None})
		entry = self._entry()
		self.assertEqual(entry["id"], answer["id"])
		self.assertEqual(
			(entry["title"], entry["location"], entry["description"], entry["private"], entry["read_only"]),
			("New one", "Room 2", "Line 1\n1 < 2 & <b>", False, None),
		)
		event = frappe.get_doc("Event", entry["event"])
		self.assertEqual((event.owner, event.event_type, event.send_reminder), (ME, "Private", 0))
		self.assertNotIn("ATTENDEE", self._file(key))
		self.assertNotIn("CLASS", self._file(key))

	def test_private_and_whole_days(self):
		answer = self._create(private=1, start="2026-12-08", end="2026-12-10", all_day=1)
		entry = self._entry()
		self.assertEqual(entry["id"], answer["id"])
		self.assertEqual((entry["start_date"], entry["end_date"]), ("2026-12-08", "2026-12-10"))
		self.assertTrue(entry["private"])
		self.assertIn("CLASS:PRIVATE", self._file(entry["uid"]))

	def test_a_public_event_that_turns_private_is_private_in_erpnext_too(self):
		self._create()
		event = self._entry()["event"]
		frappe.db.set_value("Event", event, "event_type", "Public")
		self._change(self._entry(), title="Moved", **LATER)
		self.assertEqual(frappe.db.get_value("Event", event, "event_type"), "Public")
		self._change(self._entry(), private=1)
		self.assertEqual(frappe.db.get_value("Event", event, "event_type"), "Private")

	def test_invitations_go_out_only_for_the_number_i_agreed_to(self):
		people = [OTHER, THIRD, OTHER, ME]
		for agreed in (0, 1, 3):
			self.assertEqual(self._create(attendees=people, notify=agreed), {"ask": 2})
		self.assertEqual(self._writes(), [])
		self.assertFalse(frappe.db.exists("Event", {"owner": ME, "subject": "New"}))
		self.assertIsNone(self._create(attendees=people, notify=2)["error"])
		entry = self._entry()
		self.assertEqual([p["email"] for p in entry["attendees"]], [OTHER, THIRD])
		text = self._file(entry["uid"])
		self.assertIn(f"ATTENDEE;ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:{OTHER}", text)
		self.assertEqual(self.sogo.calendars[OTHER], {})  # never written by us

	def test_only_colleagues_can_be_invited(self):
		with self.assertRaisesRegex(frappe.ValidationError, "Only colleagues"):
			self._create(attendees=["stranger@example.com"], notify=1)
		self.assertEqual(self._writes(), [])

	def test_something_other_than_a_list_of_attendees_is_refused(self):
		for attendees in ("5", '"ben"', '{"a": 1}', "[[1]]", "[", 5, [{"a": 1}]):
			with self.subTest(attendees):
				with self.assertRaisesRegex(frappe.ValidationError, "list of people is not valid"):
					self._create(attendees=attendees, notify=1)
		self.assertEqual(self._writes(), [])

	def test_sent_twice_it_is_made_once(self):
		key = str(uuid.uuid4())
		self.assertEqual(self._create(key), self._create(key))
		self.assertEqual(frappe.db.count("Event", {"custom_mailcow_uid": key}), 1)

	def test_a_failed_one_is_kept_and_sent_again(self):
		self.sogo.down = True
		self.assertIn("503", self._create()["error"])
		self.sogo.down = False
		entry = self._entry()
		self.assertFalse(entry["in_mailcow"])
		self.assertIn("503", entry["sync_error"])
		self.assertEqual(shared_calendar.send_again(entry["event"]), {"error": None})
		entry = self._entry()
		self.assertTrue(entry["in_mailcow"])
		self.assertIsNone(entry["sync_error"])

	def test_incomplete_or_wrong_values_are_refused(self):
		for wrong in (
			{"title": "  "},
			{"start": ""},
			{"start": "soon"},
			{"end": START},
			{"end": "2026-12-07 10:00:00"},
			{"key": "../../x"},
		):
			with self.assertRaises(frappe.ValidationError, msg=wrong):
				self._create(**wrong)
		self.assertEqual(self._writes(), [])

	def test_pasted_control_characters_are_left_out(self):
		# a line break in Word is "\v"; none of them may be in the XML that SOGo answers with
		self.assertIsNone(
			self._create(title="Lunch\x07 with\vKim", description="One\vTwo\rThree\x00")["error"]
		)
		entry = self._entry()
		self.assertEqual((entry["title"], entry["description"]), ("Lunch with Kim", "One\nTwo\nThree"))

	# --- change -------------------------------------------------------------------------------

	def test_one_made_on_the_phone_moves_there_and_keeps_the_rest(self):
		entry = self._phone(uid="another-file-name")
		answer = self._change(entry, **LATER)
		self.assertEqual(answer, {"id": f"phone-1:{LATER['start']}", "error": None})
		self.assertEqual(self._entry()["id"], answer["id"])
		text = self._file("another-file-name")
		self.assertEqual(list(self.sogo.calendars[ME]), ["another-file-name"])
		self.assertIn("DTSTART;TZID=America/New_York:20261209T080000\r\n", text)
		self.assertIn("DTEND;TZID=America/New_York:20261209T093000\r\n", text)
		self.assertIn("SEQUENCE:5\r\n", text)

		def rest(value):
			return re.sub(r"(?m)^(DTSTART|DTEND|DTSTAMP|LAST-MODIFIED|SEQUENCE).*\r\n", "", value)

		self.assertEqual(rest(text), rest(FROM_PHONE))  # alarm, folded and unknown lines included
		self.assertFalse(frappe.db.exists("Event", {"custom_mailcow_uid": "phone-1"}))

	def test_a_change_on_the_phone_in_the_meantime_wins(self):
		entry = self._phone()
		newer = FROM_PHONE.replace("Lunch", "Lunch with Kim")
		self.sogo.put(ME, newer)
		for call in (lambda: self._change(entry, **LATER), lambda: self._delete(entry)):
			self.assertRaises(AppointmentChanged, call)
			# without asking for a refresh: not the copy read before
			self.assertEqual(self._calendar()["entries"][0]["title"], "Lunch with Kim")
		self.assertEqual(self._file("phone-1"), newer)
		self.assertEqual(self._writes(), [])
		self.sogo.delete(ME, "phone-1")
		self.assertRaises(AppointmentChanged, self._change, entry, **LATER)

	def test_people_read_why_mailcow_could_not_be_changed(self):
		entry = self._phone()
		self.sogo.down = True
		frappe.clear_messages()
		self.assertRaises(CalendarUnavailable, self._change, entry, **LATER)
		self.assertIn("503", frappe.get_message_log()[0]["message"])
		frappe.clear_messages()

	def test_a_change_between_reading_and_writing_wins_too(self):
		entry = self._phone()
		newer = FROM_PHONE.replace("Lunch", "Lunch with Kim")
		change = shared_calendar.change_ics

		def phone_is_faster(text, changes):
			self.sogo.put(ME, newer)
			return change(text, changes)

		with patch.object(shared_calendar, "change_ics", phone_is_faster):
			self.assertRaises(AppointmentChanged, self._change, entry, **LATER)
		self.assertEqual(self._file("phone-1"), newer)

	def test_a_change_between_reading_and_deleting_wins_too(self):
		entry = self._phone()
		newer = FROM_PHONE.replace("Lunch", "Lunch with Kim")
		remove = shared_calendar.remove_appointment

		def phone_is_faster(mailbox, found):
			self.sogo.put(ME, newer)
			return remove(mailbox, found)

		with patch.object(shared_calendar, "remove_appointment", phone_is_faster):
			self.assertRaises(AppointmentChanged, self._delete, entry)
		self.assertEqual(self._file("phone-1"), newer)

	def test_with_an_event_both_change(self):
		self._create(description="Agenda")
		entry = self._entry()
		self._change(entry, title="Changed", private=1, **LATER)
		event = frappe.get_doc("Event", entry["event"])
		self.assertEqual(
			(event.subject, str(event.starts_on), str(event.ends_on), event.get(sync_event.PRIVATE_FIELD)),
			("Changed", LATER["start"], LATER["end"], 1),
		)
		self.assertEqual(event.description, "<p>Agenda</p>")
		self.assertIn("CLASS:PRIVATE", self._file(entry["uid"]))
		self._change(self._entry(), private=0)
		self.assertIn("CLASS:PUBLIC", self._file(entry["uid"]))
		self.assertEqual(frappe.db.get_value("Event", event.name, sync_event.PRIVATE_FIELD), 0)

	def test_what_the_phone_added_to_an_event_survives_a_change(self):
		self._create()
		entry = self._entry()
		text = self._file(entry["uid"])
		guest = "ATTENDEE;PARTSTAT=ACCEPTED;CN=Guest:mailto:guest@example.org"
		text = text.replace("SUMMARY:New", f"SUMMARY:Renamed on the phone\r\n{guest}")
		self.sogo.put(ME, text)
		self._change(self._entry(), notify=1, location="Room 3")
		self.assertIn(guest, self._file(entry["uid"]))
		event = frappe.get_doc("Event", entry["event"])
		self.assertEqual((event.subject, event.location), ("Renamed on the phone", "Room 3"))

	def test_a_long_title_is_never_cut(self):
		title = "Quarterly planning " * 20  # Event.subject is a text column, without the usual 140 characters
		self._create(title=title)
		entry = self._entry()
		self.assertIsNone(self._change(entry, **LATER)["error"])
		self.assertIsNone(sync_event.push_event(entry["event"]))  # as after a change in Desk
		self.assertEqual(self._entry()["title"], title.strip())
		self.assertEqual(frappe.db.get_value("Event", entry["event"], "subject"), title.strip())

	def test_a_place_too_long_for_the_event_stays_whole_in_mailcow(self):
		self._create(location="Room 1")
		entry = self._entry()
		whole = "Conference centre, building " * 8  # 224 characters, Event.location has room for 140
		self.sogo.put(ME, self._file(entry["uid"]).replace("LOCATION:Room 1", f"LOCATION:{whole}"))
		self._change(self._entry(), **LATER)
		event = frappe.get_doc("Event", entry["event"])
		self.assertEqual(event.location, whole[:140])
		for make_public in (False, True):
			self.assertIsNone(sync_event.push_event(event.name, make_public))  # as after a change in Desk
			self.assertEqual(self._entry()["location"], whole.strip())

		for place in (whole[:100], "Room 2", ""):
			frappe.db.set_value("Event", event.name, "location", place)
			self.assertIsNone(sync_event.push_event(event.name))
			self.assertEqual(self._entry()["location"], place.strip())

	def test_a_failed_change_changes_nothing(self):
		self._create()
		entry = self._entry()
		before = self._file(entry["uid"])
		find = shared_calendar.find_appointment

		def then_down(*args, **kwargs):
			found = find(*args, **kwargs)
			self.sogo.down = True
			return found

		frappe.db.savepoint("request")
		with patch.object(shared_calendar, "find_appointment", then_down):
			self.assertRaises(CalendarUnavailable, self._change, entry, title="Lost")
		frappe.db.rollback(save_point="request")  # as Frappe does after an exception
		self.sogo.down = False
		self.assertEqual(self._file(entry["uid"]), before)
		self.assertEqual(frappe.db.get_value("Event", entry["event"], "subject"), "New")

	def test_an_update_or_cancellation_to_people_is_asked_for(self):
		self._create(attendees=[OTHER, THIRD], notify=2)
		entry = self._entry()
		sent = len(self._writes())
		self.assertEqual(self._change(entry, **LATER), {"ask": 2})
		self.assertEqual(self._delete(entry), {"ask": 2})
		self.assertEqual(self._delete(entry, notify=1), {"ask": 2})
		self.assertEqual(len(self._writes()), sent)
		self.assertIsNone(self._change(entry, notify=2, **LATER)["error"])
		self.assertEqual(self._delete(self._entry(), notify=2), {"deleted": True})

	def test_an_event_that_never_arrived_can_be_changed(self):
		self.sogo.down = True
		self._create()
		self.sogo.down = False
		self.assertIsNone(self._change(self._entry(), title="Now")["error"])
		self.assertEqual(self._entry("Now")["in_mailcow"], True)

	def test_a_change_is_seen_by_everyone_at_once(self):
		entry = self._phone()
		self.sogo.share(ME, OTHER, "PublicViewer")
		frappe.set_user(OTHER)
		week = ("2026-12-07T00:00:00+00:00", "2026-12-14T00:00:00+00:00")
		seen = shared_calendar.slot_cache.get_slots(ME, *week)
		self.assertEqual([s["subject"] for s in seen], ["Lunch"])
		self.assertFalse({"attendees", "organizer", "etag"} & seen[0].keys())
		frappe.set_user(ME)
		self._change(entry, title="Dinner")
		frappe.set_user(OTHER)
		self.assertEqual([s["subject"] for s in shared_calendar.slot_cache.get_slots(ME, *week)], ["Dinner"])

	# --- delete -------------------------------------------------------------------------------

	def test_delete_removes_it_everywhere(self):
		self._create()
		entry = self._entry()
		self._delete(entry)
		self.assertEqual(self.sogo.calendars[ME], {})
		self.assertFalse(frappe.db.exists("Event", entry["event"]))
		self._delete(self._phone())
		self.assertEqual(self.sogo.calendars[ME], {})

	def test_an_appointment_without_an_address_never_deletes_the_calendar(self):
		for file in ("", ".", ".."):
			found = sync_event.CalendarObject(file, '"gcs1"', FROM_PHONE)
			self.assertRaises(CalendarUnavailable, sync_event.remove_appointment, ME, found)
		self.assertEqual(self._writes(), [])

	# --- not mine to change -------------------------------------------------------------------

	def test_an_invitation_from_someone_else_is_read_only(self):
		self.sogo.put(
			ME,
			ics(
				"inv",
				"20261208T080000Z",
				"20261208T090000Z",
				"Theirs",
				f"ORGANIZER:MAILTO:{OTHER}",
				f"ATTENDEE:mailto:{ME}",
			),
		)
		entry = self._entry()
		self.assertEqual(entry["read_only"], "invitation")
		self._assert_refused(entry)

	def test_a_repeating_one_is_read_only(self):
		self.sogo.put(ME, ics("rep", "20261201T080000Z", "20261201T090000Z", "Weekly", "RRULE:FREQ=WEEKLY"))
		entry = self._entry()
		self.assertEqual(entry["read_only"], "repeating")
		self._assert_refused(entry)

	def test_leave_and_other_records_are_read_only(self):
		event = self._event(
			custom_mailcow_synched=1, reference_doctype="Leave Application", reference_docname="LAP-1"
		)
		self.sogo.put(ME, ics(event.name, "20261208T080000Z", "20261208T090000Z", "Leave"))
		entry = self._entry()
		self.assertEqual((entry["read_only"], entry["record"]["name"]), ("record", "LAP-1"))
		self._assert_refused(entry)
		# also when the page claims that it is not in Mailcow
		self._assert_refused({**entry, "etag": ""})

	def test_a_colleagues_event_and_calendar_are_refused(self):
		event = self._event(owner=OTHER, custom_mailcow_uid="theirs")
		self.sogo.put(OTHER, ics("theirs", "20261208T080000Z", "20261208T090000Z", "Theirs"))
		self.sogo.share(OTHER, ME, "PublicModifier", "ObjectEraser")
		entry = {"uid": "theirs", "start": START, "etag": self.sogo.etag(OTHER, "theirs")}
		self.assertRaises(AppointmentChanged, self._change, entry, title="Mine now")
		self.assertRaises(AppointmentChanged, self._delete, entry)
		self._assert_refused({**entry, "etag": ""})
		self.assertRaises(frappe.PermissionError, shared_calendar.send_again, event.name)
		self.assertEqual(self._writes(), [])
		self.assertEqual({login for _m, _owner, login in self.sogo.logins}, {ME})

	def test_a_sent_event_cannot_be_changed_without_its_version(self):
		self._create()
		entry = {**self._entry(), "etag": ""}
		self.assertRaises(AppointmentChanged, self._change, entry, title="Blind")
		self.assertRaises(AppointmentChanged, self._delete, entry)

	def test_while_mailcow_is_away_sent_ones_are_read_only(self):
		self._create()
		self.sogo.down = True
		self.assertEqual(self._entry()["read_only"], "unavailable")

	def test_an_entry_is_somebody_elses_unless_said_otherwise(self):
		# #2481 builds colleagues' entries with the same function
		self._phone(
			FROM_PHONE.replace(
				"SEQUENCE:4", f"SEQUENCE:4\r\nORGANIZER:mailto:{ME}\r\nATTENDEE:mailto:{OTHER}"
			)
		)
		slot = sync_event.read_slots(ME, ME, "2026-12-07T00:00:00Z", "2026-12-14T00:00:00Z")[0]
		mine = shared_calendar._entry_from_slot(slot, None, ME)
		self.assertEqual(
			(mine["read_only"], [person["email"] for person in mine["attendees"]]), (None, [OTHER])
		)
		theirs = shared_calendar._entry_from_slot(slot, None)
		self.assertEqual((theirs["read_only"], theirs["attendees"]), ("other", []))

	def test_guests_get_nowhere(self):
		frappe.set_user("Guest")
		for call in (
			self._create,
			lambda: shared_calendar.change_appointment("a", START, {}),
			lambda: shared_calendar.delete_appointment("a", START),
			lambda: shared_calendar.send_again("a"),
		):
			self.assertRaises(frappe.PermissionError, call)


class TestIcsChange(CalendarTestCase):
	"""The file itself, without a server."""

	NOON = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)

	def _changed(self, *lines, **changes):
		text = ics("a", "20261208T080000Z", "20261208T090000Z", "Old", *lines)
		return ics_change.change_appointment(text, changes)

	def test_confidential_stays_confidential(self):
		self.assertIn("CLASS:CONFIDENTIAL", self._changed("CLASS:CONFIDENTIAL", private=True))
		self.assertIn("CLASS:CONFIDENTIAL", self._changed("CLASS:CONFIDENTIAL", title="New"))
		self.assertIn("CLASS:PUBLIC", self._changed("CLASS:CONFIDENTIAL", private=False))

	def test_from_hours_to_whole_days_and_back(self):
		text = self._changed("DURATION:PT1H", start=date(2026, 12, 9), end=date(2026, 12, 10), all_day=True)
		self.assertIn("DTSTART;VALUE=DATE:20261209\r\nDTEND;VALUE=DATE:20261211\r\n", text)
		self.assertNotIn("DURATION", text)
		text = ics_change.change_appointment(text, {"start": self.NOON, "end": self.NOON.replace(hour=13)})
		self.assertIn("DTSTART:20261209T120000Z\r\nDTEND:20261209T130000Z\r\n", text)

	def test_a_local_start_in_another_zone_is_the_same_moment(self):
		berlin = pytz.timezone("Europe/Berlin")
		start = berlin.localize(datetime(2026, 12, 9, 13))
		self.assertIn(
			"DTSTART:20261209T120000Z",
			self._changed(start=start, end=berlin.localize(datetime(2026, 12, 9, 14))),
		)

	def test_long_and_special_text(self):
		title = "Ärger, Öl; und \\ " + "ü" * 80
		text = self._changed("X-ALT-DESC;FMTTYPE=text/html:<b>Old</b>", title=title, description="a\nb")
		self.assertTrue(all(len(line.encode()) <= 75 for line in text.split("\r\n")))
		self.assertNotIn("X-ALT-DESC", text)
		(slot,) = shared_calendar.slots_from_ics(
			text, self.NOON.replace(day=1), self.NOON.replace(day=30), pytz.UTC
		)
		self.assertEqual((slot["subject"], slot["description"]), (" ".join(title.split()), "a\nb"))

	def test_a_line_break_in_a_title_adds_no_line(self):
		text = self._changed(title="a\r\nATTENDEE:mailto:x@example.com")
		self.assertNotIn("\r\nATTENDEE", text)

	def test_the_place_of_a_repeating_one_is_the_usual_one(self):
		moved = (
			"BEGIN:VEVENT\r\nUID:a\r\nRECURRENCE-ID:20261209T080000Z\r\nLOCATION:Elsewhere\r\nEND:VEVENT\r\n"
		)
		text = ics("a", "20261208T080000Z", "20261208T090000Z", "A", "LOCATION:Main Street 5\\, Berlin")
		self.assertEqual(
			ics_change.place(text.replace("BEGIN:VEVENT", moved + "BEGIN:VEVENT")), "Main Street 5, Berlin"
		)
		self.assertEqual(ics_change.place(FROM_PHONE), "")

	def test_a_repeating_one_is_refused(self):
		self.assertRaises(ValueError, self._changed, "RRULE:FREQ=DAILY", title="New")
