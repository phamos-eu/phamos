# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The fake SOGo itself (#2479): later calendar tests rely on its sharing."""

from xml.etree import ElementTree

import requests
from phamos.tests.compat import FrappeTestCase

from phamos.tests.fake_sogo import API_KEY, FakeSogo, add_demo_data, ics


ANNA, BEN = ("anna@example.com", "a"), ("ben@example.com", "b")
REPORT = (
	'<C:calendar-query xmlns:C="urn:ietf:params:xml:ns:caldav"><C:filter><C:comp-filter name="VEVENT">'
	'<C:time-range start="20261207T000000Z" end="20261214T000000Z"/></C:comp-filter></C:filter></C:calendar-query>'
)


class TestFakeSogo(FrappeTestCase):
	def setUp(self):
		self.sogo = FakeSogo().start()
		self.addCleanup(self.sogo.stop)
		for person in (ANNA, BEN):
			self.sogo.add_user(*person)
		for klass in ("PUBLIC", "PRIVATE"):
			text = ics(
				klass,
				"20261208T080000Z",
				"20261208T090000Z",
				f"{klass} title",
				f"CLASS:{klass}",
				"LOCATION:Here",
			)
			self.sogo.put(ANNA[0], text)
		self.url = f"{self.sogo.url}/SOGo/dav/{ANNA[0]}/Calendar/personal/"

	def _ask(self, method, person=BEN, body=None, file="", **headers):
		return requests.request(method, self.url + file, auth=person, data=body, headers=headers, timeout=5)

	def _acl(self, command, person=ANNA):
		body = f'<acl-query xmlns="urn:inverse:params:xml:ns:inverse-dav">{command}</acl-query>'
		return self._ask("POST", person, body)

	def test_what_a_colleague_sees_follows_the_roles(self):
		self.assertEqual(self._ask("REPORT", body=REPORT).status_code, 404)
		roles = "<PublicViewer/><PrivateDAndTViewer/>"
		self.assertEqual(self._acl(f'<set-roles user="{BEN[0]}">{roles}</set-roles>').status_code, 204)
		text = self._ask("REPORT", body=REPORT).text
		self.assertIn("PUBLIC title", text)
		self.assertNotIn("PRIVATE title", text)
		self.assertNotIn("UID:PRIVATE", text)
		self.assertEqual(text.count("X-SOGo-Secure:YES"), 1)
		self.assertIn("(Private event)", text)

		self.assertEqual(
			self._acl(f'<set-roles user="{BEN[0]}"><PublicViewer/></set-roles>').status_code, 204
		)
		self.assertEqual(self._ask("REPORT", body=REPORT).text.count("BEGIN:VEVENT"), 1)
		self._acl(f'<remove-user user="{BEN[0]}"/>')
		self.assertEqual(self._ask("REPORT", body=REPORT).status_code, 404)

	def test_the_owner_reads_shares_and_nobody_else_sets_them(self):
		self._acl(f'<set-roles user="{BEN[0]}"><PublicViewer/></set-roles>')
		users = self._acl("<user-list/>")
		self.assertEqual(users.status_code, 207)
		self.assertEqual([el.text for el in ElementTree.fromstring(users.content).iterfind("user/id")], [BEN[0]])
		roles = ElementTree.fromstring(self._acl(f'<roles user="{BEN[0]}"/>').content)
		self.assertEqual([el.tag for el in roles], ["PublicViewer"])
		self.assertEqual(
			self._acl(f'<set-roles user="{BEN[0]}"><PublicModifier/></set-roles>', BEN).status_code, 400
		)

	def test_writing_needs_the_right_for_it(self):
		new = ics("new", "20261209T080000Z", "20261209T090000Z", "New")
		self.sogo.share(ANNA[0], BEN[0], "PublicViewer")
		self.assertEqual(self._ask("PUT", body=new, file="new.ics").status_code, 403)
		self.sogo.share(ANNA[0], BEN[0], "PublicViewer", "ObjectCreator", "ObjectEraser")
		self.assertEqual(self._ask("PUT", body=new, file="new.ics").status_code, 201)
		self.assertEqual(self._ask("PUT", ANNA, new, "new.ics", **{"If-None-Match": "*"}).status_code, 412)
		self.assertEqual(self._ask("DELETE", file="new.ics").status_code, 204)
		self.assertEqual(self._ask("DELETE", file="new.ics").status_code, 404)

	def test_a_wrong_password_and_the_mailcow_api(self):
		self.assertEqual(self._ask("PROPFIND", (ANNA[0], "wrong")).status_code, 401)
		self.assertEqual(self._ask("PROPFIND", ANNA, Depth="1").text.count("<D:response>"), 3)
		payload = {"username": ANNA[0], "app_passwd": "new-pw"}
		url = f"{self.sogo.url}/api/v1/add/app-passwd"
		self.assertEqual(requests.post(url, json=payload, timeout=5).status_code, 401)
		answer = requests.post(url, json=payload, headers={"X-API-Key": API_KEY}, timeout=5)
		self.assertEqual(answer.json()[0]["type"], "success")
		self.assertEqual(self._ask("PROPFIND", (ANNA[0], "new-pw")).status_code, 207)

	def test_the_demo_data_is_complete(self):
		add_demo_data(self.sogo)
		self.assertGreater(len(self.sogo.calendars["anna@calendar-test.localhost"]), 10)

	def test_a_change_needs_the_current_version(self):
		file = "PUBLIC.ics"
		etag = self._ask("GET", ANNA, file=file).headers["ETag"]
		self.assertIn(f"<D:getetag>{etag}</D:getetag>", self._ask("REPORT", ANNA, REPORT).text)
		new = ics("PUBLIC", "20261209T080000Z", "20261209T090000Z", "Moved")
		self.assertEqual(self._ask("PUT", ANNA, new, file, **{"If-Match": etag}).status_code, 204)
		for method in ("PUT", "DELETE"):
			self.assertEqual(self._ask(method, ANNA, new, file, **{"If-Match": etag}).status_code, 412)
		self.assertIn("Moved", self._ask("GET", ANNA, file=file).text)
