# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""A small stand-in for Mailcow with SOGo, for tests and the local test site (#2479).

Calendars must never be tried out on the real mail server. This one keeps a few mailboxes in memory
and answers the calls phamos makes, each with the login of the person asking:

- CalDAV on /SOGo/dav/<owner>/Calendar/personal/: REPORT, PROPFIND, and GET, PUT, DELETE of one .ics.
  Each has an ETag; PUT and DELETE with If-Match answer 412 when it is no longer that version.
- sharing, as a POST of an `acl-query` (namespace urn:inverse:params:xml:ns:inverse-dav) on the same
  address: set-roles, remove-user, roles, user-list. A colleague has one role per class (Public,
  Private, Confidential): Viewer, Modifier and Responder see everything, DAndTViewer only date and
  time, no role sees nothing. ObjectCreator may add and ObjectEraser delete. Someone without an entry
  gets the rights of "<default>", else `default_roles` (the server's default, see MAILCOW_DEFAULT).
- Mailcow's API: get/mailbox and add/app-passwd, for "Connect my calendar"

In a test:

	with FakeSogo() as sogo:
		sogo.add_user("anna@example.com", "secret")
		sogo.put("anna@example.com", ics("standup", "20261224T090000Z", "20261224T093000Z", "Standup"))
		... Mailcow Settings.base_url = sogo.url ...
		sogo.delay = 9      # answers slowly
		sogo.down = True    # answers 503
		sogo.delays["anna@example.com"] = 9     # only this mailbox is slow

As a server, with made-up people and appointments around today (state survives a restart):

	python phamos/tests/fake_sogo.py --port 8022 --state /path/to/state.json --demo

	curl 'http://127.0.0.1:8022/fake?delay=9'     # slow; delay=0 is normal again
	curl 'http://127.0.0.1:8022/fake?delay=9&owner=anna@example.com'     # only this mailbox
	curl 'http://127.0.0.1:8022/fake?down=1'      # down; down=0 is normal again

It listens on 127.0.0.1 only and uses nothing but the standard library. Where SOGo's exact answer is
not known from its source, the code says "assumed".
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import threading
import time
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from xml.etree import ElementTree
from xml.sax.saxutils import escape


API_KEY = "fake-api-key"
CLASSES = ("Public", "Private", "Confidential")
EVERYONE = "<default>"
# SOGoCalendarDefaultRoles in the sogo.conf that Mailcow ships
MAILCOW_DEFAULT = ("PublicViewer", "ConfidentialDAndTViewer", "PrivateDAndTViewer")
READS_ALL = ("Viewer", "Modifier", "Responder")
CALDAV_NAMESPACE = "urn:ietf:params:xml:ns:caldav"
# What SOGo leaves of an appointment for someone who may only see date and time
# (SOGoCalendarComponent.m, _filterComponent).
SECURE_PROPERTIES = ("DTSTAMP", "DTSTART", "DTEND", "DUE", "EXDATE", "EXRULE", "RRULE", "RECURRENCE-ID")
CALENDAR_PATH = re.compile(r"^/SOGo/dav/(?P<owner>[^/]+)/Calendar/(?P<folder>[^/]+)/(?P<file>[^/]*\.ics)?$")


def ics(uid: str, start: str, end: str, summary: str, *lines: str, more: str = "") -> str:
	"""One calendar object. `start` and `end` are iCalendar values ("20261224T090000Z", or
	"20261224" for a whole day); `lines` are further lines of the VEVENT, `more` further VEVENTs."""

	def moment(name, value):
		return f"{name};VALUE=DATE:{value}" if len(value) == 8 else f"{name}:{value}"

	return "\r\n".join(
		[
			"BEGIN:VCALENDAR",
			"VERSION:2.0",
			"PRODID:-//phamos//Fake SOGo//EN",
			"BEGIN:VEVENT",
			f"UID:{uid}",
			"DTSTAMP:20260101T000000Z",
			moment("DTSTART", start),
			moment("DTEND", end),
			f"SUMMARY:{summary}",
			*lines,
			"END:VEVENT",
			*([more.strip()] if more else []),
			"END:VCALENDAR",
			"",
		]
	)


class FakeSogo:
	def __init__(self, port: int = 0, state: str | None = None):
		self.delay = 0.0
		self.delays: dict[str, float] = {}  # calendar's owner -> seconds, on top of `delay`
		self.down = False
		self.drip = 0.0  # seconds between two pieces of an answer
		self.drip_headers = False  # already from the first line, else only the text
		self.cut_off = threading.Event()  # a caller has hung up before it had the whole answer
		self.requests: list[tuple[str, str]] = []  # (method, path), for tests to look at
		self.logins: list[tuple[str, str, str]] = []  # (method, calendar's owner, who logged in)
		self.mails: list[str] = []  # colleagues SOGo has sent a mail about a share
		self.default_roles: tuple[str, ...] = ()
		self._lock = threading.RLock()
		self._state = Path(state) if state else None
		self.passwords: dict[str, list[str]] = {}
		self.calendars: dict[str, dict[str, str]] = {}  # owner -> uid -> ICS
		self.shares: dict[str, dict[str, list[str]]] = {}  # owner -> colleague -> roles
		if self._state and self._state.exists():
			saved = json.loads(self._state.read_text())
			self.passwords, self.calendars, self.shares = (
				saved[k] for k in ("passwords", "calendars", "shares")
			)
		self._server = ThreadingHTTPServer(("127.0.0.1", port), type("Handler", (_Handler,), {"sogo": self}))
		self._server.daemon_threads = True
		self.url = f"http://127.0.0.1:{self._server.server_address[1]}"

	def start(self) -> FakeSogo:
		threading.Thread(target=self._server.serve_forever, daemon=True).start()
		return self

	def stop(self):
		self._server.shutdown()
		self._server.server_close()

	def __enter__(self):
		return self.start()

	def __exit__(self, *_args):
		self.stop()

	def serve_forever(self):
		self._server.serve_forever()

	# --- data -------------------------------------------------------------------------------------

	def add_user(self, email: str, *passwords: str):
		with self._lock:
			self.passwords.setdefault(email, []).extend(passwords)
			self.calendars.setdefault(email, {})
			self.shares.setdefault(email, {})
			self.save()

	def put(self, owner: str, text: str, uid: str | None = None):
		with self._lock:
			self.calendars[owner][uid or re.search(r"^UID:(.+?)\r?$", text, re.M)[1]] = text
			self.save()

	def etag(self, owner: str, uid: str) -> str:
		"""SOGo's own begins with "gcs" and is compared as it is, quotes included."""
		return f'"gcs{hashlib.md5(self.calendars[owner][uid].encode()).hexdigest()[:8]}"'

	def delete(self, owner: str, uid: str) -> bool:
		with self._lock:
			found = self.calendars[owner].pop(uid, None) is not None
			self.save()
		return found

	def share(self, owner: str, colleague: str, *roles: str):
		"""Give a colleague exactly these roles, e.g. "PublicViewer", "PrivateDAndTViewer"."""
		with self._lock:
			if roles:
				self.shares[owner][colleague] = list(roles)
			else:
				self.shares[owner].pop(colleague, None)
			self.save()

	def save(self):
		if self._state:
			data = {"passwords": self.passwords, "calendars": self.calendars, "shares": self.shares}
			self._state.write_text(json.dumps(data, indent=1))

	# --- rights -----------------------------------------------------------------------------------

	def roles(self, owner: str, viewer: str) -> list[str]:
		"""The rights in effect (SOGoGCSFolder.m, aclsForUser)."""
		shares = self.shares.get(owner, {})
		return shares.get(viewer) or shares.get(EVERYONE) or list(self.default_roles)

	def visible(self, owner: str, viewer: str, text: str) -> str | None:
		"""A calendar object as the viewer gets it: in full, date and time only, or not at all."""
		if owner == viewer:
			return text
		found = re.search(r"^CLASS:(\w+)", text, re.M)
		klass = found[1].capitalize() if found and found[1].capitalize() in CLASSES else "Public"
		roles = self.roles(owner, viewer)
		if any(f"{klass}{role}" in roles for role in READS_ALL):
			return text
		if f"{klass}DAndTViewer" in roles:
			return _date_and_time_only(text, klass)
		return None


def _date_and_time_only(text: str, klass: str) -> str:
	"""SOGo's version without details: a neutral title, a hashed UID and X-SOGo-Secure."""
	lines, inside = [], False
	for line in re.sub(r"\r?\n[ \t]", "", text).splitlines():
		if line == "BEGIN:VEVENT":
			inside = True
			lines.append(line)
		elif line == "END:VEVENT":
			inside = False
			lines += [f"SUMMARY:({klass} event)", "X-SOGo-Secure:YES", line]
		elif not inside or re.split("[;:]", line)[0].upper() in SECURE_PROPERTIES:
			lines.append(line)
		elif line.startswith("UID:"):
			lines.append("UID:" + hashlib.sha256(b"salt" + line[4:].encode()).hexdigest())
	return "\r\n".join(lines) + "\r\n"


def _outside(text: str, start: str, end: str) -> bool:
	"""Whether an object certainly lies outside a time-range. A repeating one always counts as
	inside, and there is a day of room for time zones: the reader has to look closely itself."""
	if re.search(r"^(RRULE|RDATE)", text, re.M):
		return False
	days = re.findall(r"^(?:DTSTART|DTEND)[^:\n]*:(\d{8})", text, re.M)
	first, last = (datetime.strptime(d, "%Y%m%d") for d in (min(days), max(days)))
	room = timedelta(days=1)
	return last + room < _day(start) or first - room > _day(end)


def _day(value: str) -> datetime:
	return datetime.strptime(value[:8], "%Y%m%d")


class _Drip:
	"""Writes a few bytes at a time."""

	def __init__(self, file, pause: float):
		self.file, self.pause = file, pause

	def write(self, data: bytes):
		for start in range(0, len(data), 8):
			self.file.write(data[start : start + 8])
			time.sleep(self.pause)

	def flush(self):
		self.file.flush()


class _Handler(BaseHTTPRequestHandler):
	sogo: FakeSogo
	protocol_version = "HTTP/1.1"

	def log_message(self, *_args):
		pass

	def __getattr__(self, name):
		if name.startswith("do_"):  # REPORT, PROPFIND, PUT …: all go the same way
			return self._handle
		raise AttributeError(name)

	def _handle(self):
		body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
		url = urlsplit(self.path)
		path = unquote(url.path)
		if path == "/fake":
			return self._switch(parse_qs(url.query))
		self.sogo.requests.append((self.command, path))
		if self.sogo.delay:
			time.sleep(self.sogo.delay)
		if self.sogo.down:
			return self._answer(503, "down")
		if path.startswith("/api/v1/"):
			return self._mailcow_api(path.removeprefix("/api/v1/"), body)
		if path.startswith("/SOGo/so/"):
			return self._answer(200, f"<h1>Fake SOGo</h1><p>{escape(path)}</p>", "text/html")

		viewer = self._viewer()
		if not viewer:
			return self._answer(401, "", headers={"WWW-Authenticate": 'Basic realm="SOGo"'})
		match = CALENDAR_PATH.match(path if path.endswith(".ics") else path.rstrip("/") + "/")
		if not match or match["folder"] != "personal" or match["owner"] not in self.sogo.calendars:
			return self._answer(404, "")
		owner = match["owner"]
		self.sogo.logins.append((self.command, owner, viewer))
		time.sleep(self.sogo.delays.get(owner, 0))
		# assumed for REPORT; SOGo's own tests expect 404 for PROPFIND and PUT without any right
		if viewer != owner and not set(self.sogo.roles(owner, viewer)) - {"None"}:
			return self._answer(404, "")
		with self.sogo._lock:
			if match["file"]:
				return self._object(owner, viewer, match["file"].removesuffix(".ics"), body)
			return self._folder(owner, viewer, path, body)

	def _viewer(self) -> str | None:
		kind, _, token = (self.headers.get("Authorization") or "").partition(" ")
		if kind != "Basic":
			return None
		email, _, password = base64.b64decode(token).decode().partition(":")
		return email if password in self.sogo.passwords.get(email, []) else None

	def _answer(self, status, body, content_type="text/plain", headers=None):
		data = body.encode()
		whole = self.wfile
		if self.sogo.drip and self.sogo.drip_headers:
			self.wfile = _Drip(whole, self.sogo.drip)
		try:
			self.send_response(status)
			for name, value in (headers or {}).items():
				self.send_header(name, value)
			self.send_header("Content-Type", f"{content_type}; charset=utf-8")
			self.send_header("Content-Length", str(len(data)))
			self.end_headers()
			if self.sogo.drip:
				self.wfile = _Drip(whole, self.sogo.drip)
			self.wfile.write(data)
		except (BrokenPipeError, ConnectionResetError):
			self.sogo.cut_off.set()  # the caller did not wait for a slow answer
			self.close_connection = True
		finally:
			self.wfile = whole

	def _switch(self, query):
		if "delay" in query:
			delay = float(query["delay"][0])
			if "owner" in query:
				self.sogo.delays[query["owner"][0]] = delay
			else:
				self.sogo.delay = delay
		if "down" in query:
			self.sogo.down = query["down"][0] == "1"
		self._answer(200, f"delay={self.sogo.delay} {self.sogo.delays} down={self.sogo.down}\n")

	# --- one appointment --------------------------------------------------------------------------

	def _object(self, owner, viewer, uid, body):
		stored = self.sogo.calendars[owner].get(uid)
		roles = self.sogo.roles(owner, viewer)
		mine = owner == viewer
		wanted = self.headers.get("If-Match")
		if self.command in ("PUT", "DELETE") and wanted and stored and wanted != self.sogo.etag(owner, uid):
			return self._answer(412, "")
		if self.command == "PUT" and wanted and not stored:
			return self._answer(412, "")
		if self.command == "PUT":
			if stored and self.headers.get("If-None-Match") == "*":
				return self._answer(412, "")
			may = any(r.endswith("Modifier") for r in roles) if stored else "ObjectCreator" in roles
			if not (mine or may):
				return self._answer(403, "")
			self.sogo.put(owner, body.decode(), uid)
			return self._answer(204 if stored else 201, "")
		if self.command == "DELETE":
			if stored is None:
				return self._answer(404, "")
			if not (mine or "ObjectEraser" in roles):
				return self._answer(403, "")
			self.sogo.delete(owner, uid)
			return self._answer(204, "")
		text = self.sogo.visible(owner, viewer, stored) if stored else None
		if self.command != "GET":
			return self._answer(405, "")
		if not text:
			return self._answer(404, "")
		return self._answer(200, text, "text/calendar", headers={"ETag": self.sogo.etag(owner, uid)})

	# --- the calendar -----------------------------------------------------------------------------

	def _folder(self, owner, viewer, path, body):
		if self.command == "REPORT":
			root = ElementTree.fromstring(body)
			span = root.find(f".//{{{CALDAV_NAMESPACE}}}time-range")
			rows = []
			for uid, text in self.sogo.calendars[owner].items():
				if span is not None and _outside(text, span.get("start"), span.get("end")):
					continue
				seen = self.sogo.visible(owner, viewer, text)
				if seen:
					rows.append(
						self._response(
							f"{path}{uid}.ics",
							self.sogo.etag(owner, uid),
							f"<C:calendar-data>{escape(seen)}</C:calendar-data>"
						)
					)
			return self._multistatus(rows)
		if self.command == "PROPFIND":
			kind = "<D:resourcetype><D:collection/><C:calendar/></D:resourcetype>"
			rows = [self._response(path, "personal", kind)]
			if self.headers.get("Depth") == "1":
				rows += [
					self._response(f"{path}{uid}.ics", self.sogo.etag(owner, uid), "<D:resourcetype/>")
					for uid, text in self.sogo.calendars[owner].items()
					if self.sogo.visible(owner, viewer, text)
				]
			return self._multistatus(rows)
		if self.command == "POST":
			return self._acl(owner, viewer, body)
		return self._answer(405, "")

	def _response(self, href, etag, prop):
		return (
			f"<D:response><D:href>{escape(href)}</D:href><D:propstat><D:prop><D:getetag>{escape(etag)}</D:getetag>"
			f"{prop}</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>"
		)

	def _multistatus(self, rows):
		self._answer(
			207,
			'<?xml version="1.0" encoding="utf-8"?>'
			f'<D:multistatus xmlns:D="DAV:" xmlns:C="{CALDAV_NAMESPACE}">{"".join(rows)}</D:multistatus>',
			"text/xml",
		)

	def _acl(self, owner, viewer, body):
		"""As in SOGoObject.m: only the first command counts, answers are 207 with plain (not
		namespaced) XML, and 204 stands for an empty one. A refused command is 400, not 403."""
		command = next(iter(ElementTree.fromstring(body)), None)
		name = command.tag.rpartition("}")[2] if command is not None else ""
		users = (
			[u for u in (command.get("users") or command.get("user") or "").split(",") if u] if name else []
		)
		shares = self.sogo.shares[owner]
		if name == "user-list":
			# others than the owner find only themselves
			rows = "".join(
				f"<user><id>{escape(u)}</id><displayName>{escape(u)}</displayName><email>{escape(u)}</email></user>"
				for u in shares
				if u != EVERYONE and viewer in (owner, u)
			)
			default = f"<default-user><id>{escape(EVERYONE)}</id></default-user>"
			return self._xml(f"<user-list>{default}{rows}</user-list>")
		if name == "roles":
			if len(users) != 1:
				return self._answer(400, "")
			if viewer not in (owner, users[0]):
				return self._answer(204, "")
			roles = self.sogo.roles(owner, users[0]) + (["Authenticated"] if users[0] == EVERYONE else [])
			return self._xml(f"<roles>{''.join(f'<{role}/>' for role in roles)}</roles>") if roles else self._answer(204, "")
		if viewer != owner or not users or owner in users:
			return self._answer(400, "")
		if name == "set-roles":
			roles = [role.tag.rpartition("}")[2] for role in command] or ["None"]
			for user in users:
				self.sogo.share(owner, user, *roles)
		elif name in ("remove-user", "remove-users"):
			for user in users:
				self.sogo.share(owner, user)
			self.sogo.mails += users
		elif name in ("add-user", "add-users"):  # adding alone gives no rights
			self.sogo.mails += users
		else:
			return self._answer(400, "")
		return self._answer(204, "")

	def _xml(self, content):
		self._answer(207, f'<?xml version="1.0" encoding="utf-8"?>\n{content}', "application/xml")

	# --- Mailcow's API ----------------------------------------------------------------------------

	def _mailcow_api(self, path, body):
		def answer(data):
			self._answer(200, json.dumps(data), "application/json")

		if self.headers.get("X-API-Key") != API_KEY:
			return self._answer(
				401, json.dumps({"type": "error", "msg": "authentication failed"}), "application/json"
			)
		if self.command == "GET" and path.startswith("get/mailbox/"):
			email = path.removeprefix("get/mailbox/")
			return answer({"username": email, "active": 1} if email in self.sogo.calendars else {})
		if self.command == "POST" and path == "add/app-passwd":
			data = json.loads(body)
			if data["username"] not in self.sogo.calendars:
				return answer([{"type": "danger", "msg": "access_denied"}])
			self.sogo.add_user(data["username"], data["app_passwd"])
			return answer([{"type": "success", "msg": ["app_passwd_added"]}])
		return self._answer(404, "")


# --- made-up people and appointments --------------------------------------------------------------

DEMO_DOMAIN = "calendar-test.localhost"
DEMO_PEOPLE = ("anna", "ben", "carla", "dilan")


def add_demo_data(sogo: FakeSogo, today: date | None = None):
	"""Four people with a week full of the cases a calendar has to get right."""
	today = today or date.today()
	monday = today - timedelta(days=today.weekday())
	anna, ben, carla, dilan = (f"{name}@{DEMO_DOMAIN}" for name in DEMO_PEOPLE)
	for person in (anna, ben, carla, dilan):
		sogo.add_user(person)

	def day(offset):
		return (monday + timedelta(days=offset)).strftime("%Y%m%d")

	def add(person, uid, offset, start, end, title, *lines, more="", last=None):
		"""Times are Berlin time ("0900"); without them the entry lasts whole days."""
		if not start:
			return sogo.put(
				person, ics(uid, day(offset), day((last or offset) + 1), title, *lines, more=more)
			)
		text = ics(
			uid, f"{day(offset)}T{start}00", f"{day(last or offset)}T{end}00", title, *lines, more=more
		)
		sogo.put(person, re.sub(r"^(DTSTART|DTEND):", r"\1;TZID=Europe/Berlin:", text, flags=re.M))

	moved = "\r\n".join(
		[
			"BEGIN:VEVENT",
			"UID:standup",
			"DTSTAMP:20260101T000000Z",
			f"RECURRENCE-ID;TZID=Europe/Berlin:{day(2)}T090000",
			f"DTSTART;TZID=Europe/Berlin:{day(2)}T140000",
			f"DTEND;TZID=Europe/Berlin:{day(2)}T141500",
			"SUMMARY:Standup (moved to the afternoon)",
			"END:VEVENT",
		]
	)
	no_thursday = f"EXDATE;TZID=Europe/Berlin:{day(3)}T090000"
	weekly = "RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"
	add(anna, "standup", 0, "0900", "0915", "Standup", weekly, no_thursday, more=moved)
	add(anna, "review", 0, "1000", "1130", "Project review with a rather long title", "LOCATION:Room 2")
	add(anna, "call", 0, "1030", "1100", "Call with a customer", "LOCATION:https://meet.example.com/abc")
	add(anna, "overlap", 0, "1045", "1200", "Pairing")
	add(anna, "doctor", 1, "0800", "0900", "Doctor", "CLASS:PRIVATE")
	add(anna, "focus", 1, "1300", "1600", "Focus time", "TRANSP:TRANSPARENT")
	add(anna, "cancelled", 2, "1000", "1100", "Workshop", "STATUS:CANCELLED")
	add(anna, "salary", 3, "1100", "1200", "Salary talk", "CLASS:CONFIDENTIAL")
	add(anna, "dinner", 3, "1930", "2200", "Team dinner", "LOCATION:Trattoria\\, Main Street 5")
	add(anna, "night", 4, "2200", "0200", "Night deployment", last=5)
	add(anna, "fair", 1, "", "", "Trade fair", last=3)
	add(anna, "birthday", 4, "", "", "Birthday of a colleague", "TRANSP:TRANSPARENT")
	notes = "DESCRIPTION:Agenda:\\n1. Numbers\\n2. Plans\\nhttps://docs.example.com/agenda"
	add(anna, "planning", 4, "1400", "1530", "Planning", notes)
	add(ben, "ben-1", 0, "0930", "1100", "Interview")
	add(ben, "ben-2", 1, "1300", "1400", "Lunch with a friend", "CLASS:PRIVATE")
	add(ben, "ben-3", 2, "", "", "Vacation", last=4)
	add(carla, "carla-1", 1, "1400", "1700", "Workshop")
	add(carla, "carla-2", 3, "0900", "1000", "One to one", "CLASS:CONFIDENTIAL")
	# Ben shares everything but private details with Anna, Carla only date and time, Dilan nothing
	sogo.share(ben, anna, "PublicViewer", "PrivateDAndTViewer", "ConfidentialDAndTViewer")
	sogo.share(carla, anna, *(f"{klass}DAndTViewer" for klass in CLASSES))


def main():
	parser = argparse.ArgumentParser(description="Fake Mailcow/SOGo on 127.0.0.1")
	parser.add_argument("--port", type=int, default=8022)
	parser.add_argument("--state", help="JSON file that keeps passwords, appointments and shares")
	parser.add_argument("--demo", action="store_true", help="put the made-up appointments into this week")
	args = parser.parse_args()
	sogo = FakeSogo(args.port, args.state)
	if args.demo:
		add_demo_data(sogo)
	print(f"Fake SOGo on {sogo.url}, API key {API_KEY}", flush=True)
	sogo.serve_forever()


if __name__ == "__main__":
	main()
