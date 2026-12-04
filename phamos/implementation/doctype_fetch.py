# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Fetch doctypes (#2267): the Implementation Doctype library learns the doctypes of each Implementation Module
from the module's source in GitHub or GitLab (`Implementation Module.repository_url`).

Every doctype that is not a child table (settings doctypes included) becomes an entry of kind "Standard DocType" with its app,
its module, the description of its definition, the doctypes it links to and when it was last seen. An entry
whose doctype is gone from the app is retired, never deleted. A failed fetch changes nothing.

Runs by hand ("Fetch doctypes" on the module) and weekly, both in the background.
"""

import json
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import quote, urlparse

import frappe
import requests
from frappe import _
from frappe import scrub
from frappe.utils import escape_html, now_datetime

KIND = "Standard DocType"
TIMEOUT = 30
DOCTYPE_JSON = re.compile(r"(?:^|/)doctype/([^/]+)/\1\.json$")
LINK_TYPES = ("Link",)
TABLE_TYPES = ("Table", "Table MultiSelect")


class FetchError(Exception):
	"""The source could not be read; nothing is changed."""


# --- where the doctypes are -------------------------------------------------------------------------------------


@dataclass
class Link:
	host: str
	project: str  # "frappe/erpnext" or "phamos/phamos"
	branch: str  # "" for the default branch
	path: str  # folder inside the repository, "" for all of it
	github: bool

	@property
	def app(self):
		"""The app the doctypes belong to: the repository's name, e.g. erpnext, frappe, eu_einvoice."""
		return self.project.rsplit("/", 1)[-1].replace("-", "_").lower()


def parse_link(url):
	"""A GitHub or GitLab link: the repository, or a folder in it with its branch.

	https://github.com/frappe/erpnext/tree/version-15/erpnext/stock
	https://git.phamos.eu/phamos/phamos/-/tree/develop/phamos/configurator
	"""
	parsed = urlparse((url or "").strip())
	if parsed.scheme not in ("http", "https") or not parsed.netloc:
		raise FetchError(_("The repository link is not a web address: {0}").format(url or "–"))
	parts = [p for p in parsed.path.split("/") if p]
	if parsed.netloc.lower() == "github.com":
		if len(parts) < 2:
			raise FetchError(_("The repository link does not name a repository: {0}").format(url))
		project, rest = "/".join(parts[:2]), parts[2:]
		branch, path = ("", "")
		if rest[:1] == ["tree"] and len(rest) >= 2:
			branch, path = rest[1], "/".join(rest[2:])
		return Link(parsed.netloc.lower(), project.removesuffix(".git"), branch, path, github=True)
	# GitLab: everything before "/-/" is the project path.
	if "-" in parts:
		cut = parts.index("-")
		project, rest = "/".join(parts[:cut]), parts[cut + 1:]
	else:
		project, rest = "/".join(parts), []
	if not project:
		raise FetchError(_("The repository link does not name a repository: {0}").format(url))
	branch, path = ("", "")
	if rest[:1] == ["tree"] and len(rest) >= 2:
		branch, path = rest[1], "/".join(rest[2:])
	return Link(parsed.netloc.lower(), project.removesuffix(".git"), branch, path, github=False)


class Source:
	"""Reads a repository: the paths of all its files, and one file's text."""

	def __init__(self, link):
		self.link = link
		self.session = requests.Session()

	def _get(self, url, **kwargs):
		try:
			# No redirects: a token must never follow a redirect to another host.
			response = self.session.get(url, timeout=TIMEOUT, allow_redirects=False, **kwargs)
		except requests.RequestException as e:
			raise FetchError(_("{0} could not be reached: {1}").format(self.link.host, e)) from e
		if response.status_code in (401, 403, 429):
			raise FetchError(_("{0} refused the request ({1}). Check the token or try again later.").format(
				self.link.host, response.status_code))
		if response.status_code == 404:
			raise FetchError(_("Not found on {0}: {1}").format(self.link.host, url))
		if response.is_redirect or not response.ok:
			raise FetchError(_("{0} answered {1}.").format(self.link.host, response.status_code))
		return response


class GitHubSource(Source):
	API = "https://api.github.com"

	def branch(self):
		if not self.link.branch:
			self.link.branch = self._get(f"{self.API}/repos/{self.link.project}").json()["default_branch"]
		return self.link.branch

	def paths(self):
		data = self._get(f"{self.API}/repos/{self.link.project}/git/trees/{quote(self.branch(), safe='')}",
			params={"recursive": "1"}).json()
		if data.get("truncated"):
			raise FetchError(_("The repository is too large to list in one go."))
		return [item["path"] for item in data.get("tree", []) if item.get("type") == "blob"]

	def read(self, path):
		# raw files are not counted against the API's hourly limit
		return self._get(f"https://raw.githubusercontent.com/{self.link.project}/{self.branch()}/{quote(path)}").text


class GitLabSource(Source):
	def __init__(self, link):
		super().__init__(link)
		self.base = f"https://{link.host}/api/v4/projects/{quote(link.project, safe='')}"
		self.headers = _gitlab_headers(link.host)

	def branch(self):
		if not self.link.branch:
			self.link.branch = self._get(self.base, headers=self.headers).json()["default_branch"]
		return self.link.branch

	def paths(self):
		paths, page = [], "1"
		while page:
			# The whole repository, like on GitHub: child tables may live in another module's folder.
			response = self._get(f"{self.base}/repository/tree", headers=self.headers, params={
				"ref": self.branch(), "recursive": "true", "per_page": 100, "page": page})
			paths += [item["path"] for item in response.json() if item.get("type") == "blob"]
			page = response.headers.get("X-Next-Page")
		return paths

	def read(self, path):
		return self._get(f"{self.base}/repository/files/{quote(path, safe='')}/raw", headers=self.headers,
			params={"ref": self.branch()}).text


def _gitlab_host():
	"""The host of GitLab Settings, e.g. git.phamos.eu, or ""."""
	url = (frappe.db.get_single_value("GitLab Settings", "gitlab_url") or "").strip()
	return urlparse(url if "//" in url else f"https://{url}").netloc.lower() if url else ""


def _gitlab_headers(host):
	"""The token of GitLab Settings, only for the GitLab it belongs to."""
	if _gitlab_host() != host:
		return {}
	from phamos.gitlab_integration.gitlab_utils import get_gitlab_headers

	try:
		return get_gitlab_headers()
	except Exception:
		return {}


def source_for(link):
	"""Only GitHub and the GitLab of GitLab Settings are read: the server never requests other hosts."""
	if link.github:
		return GitHubSource(link)
	if link.host and link.host == _gitlab_host():
		return GitLabSource(link)
	raise FetchError(_("Only github.com and {0} can be read, not {1}.").format(_gitlab_host() or "GitLab", link.host))


# --- reading doctype definitions --------------------------------------------------------------------------------


def doctype_paths(paths, prefix=""):
	"""{scrubbed doctype name: path} of the doctype definitions in `paths`, under `prefix` when given."""
	prefix = prefix.strip("/")
	found = {}
	for path in paths:
		match = DOCTYPE_JSON.search(path)
		if match and (not prefix or path == prefix or path.startswith(prefix + "/")):
			found.setdefault(match.group(1), path)
	return found


def links_of(meta, child_meta):
	"""Doctypes `meta` links to: its Link fields and those of its child tables (one level), sorted."""
	targets = set()

	def collect(fields):
		for field in fields or []:
			if field.get("fieldtype") in LINK_TYPES and field.get("options"):
				targets.add(field["options"])

	collect(meta.get("fields"))
	for field in meta.get("fields") or []:
		if field.get("fieldtype") in TABLE_TYPES and field.get("options"):
			child = child_meta(field["options"])
			if child:
				collect(child.get("fields"))
	targets.discard(meta.get("name"))
	return sorted(targets)


def read_doctypes(source, prefix):
	"""{doctype name: {"description", "links_to"}} of the doctypes under `prefix`, without child tables.
	Singles (settings) are included: setting them up is part of the work. Child tables anywhere in the
	repository are read for their links."""
	everywhere = doctype_paths(source.paths())
	in_scope = doctype_paths(everywhere.values(), prefix)
	cache = {}

	def meta_at(path):
		if path not in cache:
			try:
				cache[path] = json.loads(source.read(path))
			except ValueError:
				cache[path] = None
		return cache[path]

	def child_meta(name):
		path = everywhere.get(scrub(name))
		return meta_at(path) if path else None

	result = {}
	for path in in_scope.values():
		meta = meta_at(path)
		if not meta or meta.get("doctype") != "DocType" or not meta.get("name"):
			continue
		if meta.get("istable"):
			continue
		result[meta["name"]] = {
			"description": " ".join((meta.get("description") or "").split()),
			"links_to": links_of(meta, child_meta),
		}
	return result


# --- writing the library ----------------------------------------------------------------------------------------

AI_DESCRIPTIONS = os.path.join(os.path.dirname(__file__), "standard_doctype_descriptions.json")


@lru_cache(maxsize=1)
def ai_descriptions():
	"""Descriptions Claude wrote for doctypes whose definition brings none: {"<doctype> · <app>": text}.
	Used only where neither the doctype nor a person wrote one; marked as source AI."""
	try:
		with open(AI_DESCRIPTIONS, encoding="utf-8") as f:
			return json.load(f)
	except (OSError, ValueError):
		return {}



def entry_name(doctype, app):
	# the same naming as ImplementationDoctype.autoname
	return f"{doctype} · {app}" if app else doctype


def fetch_module(module, source=None):
	"""Fetch the doctypes of one Implementation Module into the library. Returns a short result text.

	Raises FetchError when the source can't be read; then nothing is changed.
	"""
	doc = frappe.get_doc("Implementation Module", module)
	link = parse_link(doc.repository_url)
	source = source or source_for(link)
	found = read_doctypes(source, link.path)
	if not found:
		raise FetchError(_("No doctypes found under {0}.").format(doc.repository_url))

	now = now_datetime()
	added = updated = 0
	seen = set()
	for doctype, info in sorted(found.items()):
		name = entry_name(doctype, link.app)
		seen.add(name)
		outcome = _upsert(name, doctype, link.app, doc.name, info, now)
		added += outcome == "added"
		updated += outcome == "updated"

	retired = 0
	for name in frappe.get_all("Implementation Doctype", filters={"module": doc.name, "kind": KIND, "retired": 0},
			pluck="name"):
		if name not in seen:
			frappe.db.set_value("Implementation Doctype", name, "retired", 1)
			retired += 1

	result = _("{0} doctypes, {1} new, {2} changed, {3} retired").format(len(found), added, updated, retired)
	doc.db_set({"doctypes_fetched_on": now, "doctypes_fetch_result": result})
	return result


def _upsert(name, doctype, app, module, info, now):
	"""Create or update one entry. Only a real change is saved (the doctype tracks changes); otherwise only
	last_seen is written."""
	links = json.dumps(info["links_to"])
	if not frappe.db.exists("Implementation Doctype", name):
		entry = frappe.get_doc({"doctype": "Implementation Doctype", "doctype_name": doctype, "app": app, "kind": KIND,
			"module": module, "last_seen": now, "links_to": links})
		if info["description"]:
			entry.description = escape_html(info["description"])
			entry.description_source = "Doctype"
		elif ai_descriptions().get(name):
			entry.description = escape_html(ai_descriptions()[name])
			entry.description_source = "AI"
		entry.flags.from_fetch = True
		entry.insert(ignore_permissions=True)
		return "added"

	entry = frappe.get_doc("Implementation Doctype", name)
	changes = {}
	if entry.kind in (None, "", KIND):
		if entry.kind != KIND:
			changes["kind"] = KIND
		if entry.module != module:
			changes["module"] = module
	if entry.retired:
		changes["retired"] = 0
	if json.loads(entry.links_to or "[]") != info["links_to"]:
		changes["links_to"] = links
	# A description is only replaced when the fetch wrote it (source Doctype) or there is none yet; an older
	# entry without a source but with a text keeps it.
	empty = not (entry.description or "").strip()
	ours = entry.description_source == "Doctype" or (not entry.description_source and empty)
	if ours and info["description"]:
		text = escape_html(info["description"])
		if entry.description != text:
			changes.update(description=text, description_source="Doctype")
	elif not entry.description_source and empty and ai_descriptions().get(name):
		changes.update(description=escape_html(ai_descriptions()[name]), description_source="AI")
	if not changes:
		frappe.db.set_value("Implementation Doctype", name, "last_seen", now, update_modified=False)
		return "seen"
	entry.update({**changes, "last_seen": now})
	entry.flags.from_fetch = True
	entry.save(ignore_permissions=True)
	return "updated"


# --- jobs -------------------------------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def fetch_doctypes(module):
	"""The "Fetch doctypes" button: runs in the background, the result shows on the module afterwards."""
	frappe.has_permission("Implementation Module", "write", doc=module, throw=True)
	if not frappe.db.get_value("Implementation Module", module, "repository_url"):
		frappe.throw(_("Set the Repository URL first."))
	frappe.enqueue(run_fetch, queue="long", timeout=1800, module=module,
		job_id=f"implementation_doctype_fetch::{module}", deduplicate=True)
	return _("Fetching the doctypes of {0} in the background. Reload the form in a few minutes.").format(module)


def run_fetch(module):
	"""Background job: fetch one module; a failure is recorded on the module and in the Error Log."""
	try:
		fetch_module(module)
		frappe.db.commit()
	except FetchError as e:
		frappe.db.rollback()
		frappe.db.set_value("Implementation Module", module, "doctypes_fetch_result",
			_("Failed: {0}").format(e), update_modified=False)
		frappe.db.commit()
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title=f"Fetch doctypes failed: {module}")
		frappe.db.set_value("Implementation Module", module, "doctypes_fetch_result",
			_("Failed, see the Error Log."), update_modified=False)
		frappe.db.commit()


def fetch_all():
	"""Weekly: every module with a repository link, one background job each."""
	for module in frappe.get_all("Implementation Module", filters={"repository_url": ["is", "set"]}, pluck="name"):
		frappe.enqueue(run_fetch, queue="long", timeout=1800, module=module,
			job_id=f"implementation_doctype_fetch::{module}", deduplicate=True)
