# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Issues for links on published documentation pages that the website can't follow (phamos/phamos#2047).

Links in a copied BookStack page are pointed at the website when the page is shown
(phamos.web_profile.docs.website_href). A BookStack link that can't be pointed there stays on
doku.phamos.eu; it is broken for the reader when its target was deleted in BookStack, and it leads
away from the website when the target is only in an unpublished book (an old copy, v13/v15).

After every content sync each shown page with such links gets ONE open Issue (decided 2026-11-21):
- found again through Issue "Reported DocType"/"Reported Document" (Phriend's reference fields,
  reused instead of a new Issue field; design check 2026-12-24)
- in the project set on the Bookstack Configuration ("Issue Project"; empty = off), type Internal
- assigned to the page's BookStack owner when that BookStack user is linked to an ERPNext user
- updated when its links change (one comment saying how many are new and fixed), closed with a
  comment when none are left or the page is no longer shown
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

import frappe
from bs4 import BeautifulSoup
from frappe import _
from frappe.utils import escape_html, get_url

REF_DOCTYPE = "Bookstack Page"
DEAD = "deleted"
UNPUBLISHED = "unpublished"
NOT_SYNCED = "not synced"
_OPEN = ["not in", ["Closed", "Resolved"]]
# Reported DocType/Document is Phriend's generic pair: a person's own report on a Bookstack Page uses it
# too. Only the job's own Issues (subject prefix it always writes) are updated or closed.
_SUBJECT_PREFIX = "[Docs] "
_OWN = {"phriend_ref_doctype": REF_DOCTYPE, "subject": ["like", _SUBJECT_PREFIX + "%"]}
_BOOKSTACK_PATH = re.compile(r"^/(books/|link/\d)")


def check_links(client, instance: str) -> int | str:
	"""Sync step "links" (after "content"): open, update or close the Issues of one instance.

	Returns the number of pages with broken links, or "off" without an Issue Project.
	"""
	project = frappe.db.get_value("Bookstack Configuration", instance, "issue_project")
	if not project:
		return "off"
	meta = frappe.get_meta("Issue")
	if not (meta.has_field("phriend_ref_doctype") and meta.has_field("phriend_ref_docname")):
		# Phriend's setup adds the reference fields after migrate; without them an Issue can't be found again
		frappe.log_error(title="Bookstack broken links: Issue has no Reported DocType/Document fields")
		return "off"

	from phamos.web_profile import docs

	index = docs._load_link_index()  # fresh: the cached one is from before this sync
	known = _known_targets(instance)
	known["partial"] = _has_exclusions(instance)
	pages = _shown_pages(instance)
	found = 0
	for page in pages:
		broken = broken_links(page.html, index, known)
		issue = _open_issue(page.name)
		if broken:
			found += 1
			if issue:
				_update_issue(issue, page, broken)
			else:
				_create_issue(page, broken, project, instance)
		elif issue:
			_close_issue(issue, _("All links of this page work on the website now."))
	# pages that left the website (unpublished, deleted, draft) keep no open Issue
	shown = {p.name for p in pages}
	for issue in frappe.get_all("Issue", filters={**_OWN, "status": _OPEN},
			fields=["name", "phriend_ref_docname"]):
		if issue.phriend_ref_docname not in shown and _page_of_instance(issue.phriend_ref_docname, instance):
			_close_issue(issue.name, _("The page is no longer shown on the website."))
	return found


def broken_links(html, index, known) -> list[dict]:
	"""[{"text", "href", "kind"}] of the BookStack links in ``html`` that the website can't follow,
	one per target, in page order. kind: DEAD (target not in BookStack), UNPUBLISHED, or NOT_SYNCED
	when the target is unknown but the sync leaves things out (it may exist, just not synced)."""
	from phamos.web_profile.docs import website_href

	out, seen = [], set()
	for a in BeautifulSoup(html or "", "html.parser").find_all("a", href=True):
		href = a["href"]
		parts = urlsplit(href)
		if parts.netloc not in index["hosts"] or not _BOOKSTACK_PATH.match(parts.path):
			continue  # other sites, anchors, and BookStack's own pages (search, shelves) are no doc links
		target = href.split("#")[0]
		if target in seen or website_href(href, index):
			continue
		seen.add(target)
		out.append({"text": " ".join(a.get_text(" ").split()) or target, "href": target,
			"kind": UNPUBLISHED if _exists(parts, known) else (NOT_SYNCED if known.get("partial") else DEAD)})
	return out


def _known_targets(instance):
	"""Everything the sync knows from BookStack, published or not: book slugs, (book, page slug),
	(book, chapter slug) and page ids."""
	books = dict(frappe.get_all("Bookstack Book", filters={"instance": instance}, fields=["name", "slug"], as_list=True))
	pages = frappe.get_all("Bookstack Page", filters={"instance": instance}, fields=["book", "slug", "bookstack_id"])
	chapters = frappe.get_all("Bookstack Chapter", filters={"instance": instance}, fields=["book", "slug"])
	return {
		"books": set(books.values()),
		"pages": {(books.get(p.book), p.slug) for p in pages},
		"chapters": {(books.get(c.book), c.slug) for c in chapters},
		"page_ids": {p.bookstack_id for p in pages},
	}


def _has_exclusions(instance):
	return bool(frappe.db.exists("Bookstack Sync Exclusion",
		{"parenttype": "Bookstack Configuration", "parent": instance}))


def _exists(parts, known):
	path = parts.path.rstrip("/")
	permalink = re.match(r"^/link/(\d+)$", path)
	if permalink:
		return int(permalink.group(1)) in known["page_ids"]
	bits = [unquote(b) for b in path.split("/")[1:]]  # books, <book>[, page|chapter, <slug>]
	if len(bits) >= 4 and bits[2] == "page":
		return (bits[1], bits[3]) in known["pages"]
	if len(bits) >= 4 and bits[2] == "chapter":
		return (bits[1], bits[3]) in known["chapters"]
	return len(bits) >= 2 and bits[1] in known["books"]


def _shown_pages(instance):
	return frappe.get_all(
		"Bookstack Page",
		filters={"instance": instance, "html": ["is", "set"]},
		fields=["name", "title", "slug", "book", "url", "owned_by", "html"],
	)


def _page_of_instance(page_name, instance):
	return frappe.db.get_value("Bookstack Page", page_name, "instance") in (None, instance)


def _open_issue(page_name):
	return frappe.db.get_value("Issue", {**_OWN, "phriend_ref_docname": page_name, "status": _OPEN}, "name")


def _subject(page):
	return f"{_SUBJECT_PREFIX}{_('Broken links')}: {page.title or page.slug}"[:140]


def _description(page, broken):
	"""What the person fixing links needs first: where to edit, then each link with what to do."""
	from phamos.web_profile import docs

	book_slug = frappe.db.get_value("Bookstack Book", page.book, "slug")
	links = []
	if page.url:
		links.append(f'<a href="{escape_html(page.url)}/edit">{escape_html(_("Edit in BookStack"))}</a>')
	if book_slug and page.slug:
		links.append(f'<a href="{escape_html(get_url(docs.page_url(book_slug, page.slug)))}">{escape_html(_("Open on phamos.eu"))}</a>')
	todo = {
		DEAD: _("Target deleted in BookStack: fix or remove the link."),
		UNPUBLISHED: _("Only in an unpublished book: change the link, or publish the target."),
		NOT_SYNCED: _("Deleted in BookStack or left out of the sync: fix the link, or include the target in the sync."),
	}
	rows = "".join(
		f"<tr><td>{escape_html(b['text'])}</td><td><a href=\"{escape_html(b['href'])}\">{escape_html(b['href'])}</a></td>"
		f"<td>{escape_html(todo[b['kind']])}</td></tr>"
		for b in broken
	)
	return (
		f"<p>{' · '.join(links)}</p>"
		f"<p>{escape_html(_('These links on the page lead nowhere or away from the website. The BookStack sync updates this list and closes the Issue when all links work.'))}</p>"
		f"<table><thead><tr><th>{escape_html(_('Link text'))}</th><th>{escape_html(_('Points to'))}</th>"
		f"<th>{escape_html(_('What to do'))}</th></tr></thead><tbody>{rows}</tbody></table>"
	)


def _create_issue(page, broken, project, instance):
	issue = frappe.new_doc("Issue")
	issue.subject = _subject(page)
	issue.project = project
	if frappe.db.exists("Issue Type", "Internal"):
		issue.issue_type = "Internal"
	issue.description = _description(page, broken)
	issue.phriend_ref_doctype = REF_DOCTYPE
	issue.phriend_ref_docname = page.name
	issue.flags.skip_issue_assistant = True  # documentation upkeep, no customer request (#2047)
	issue.insert(ignore_permissions=True)  # written by the sync job, not by a user
	owner = _erpnext_user(page.owned_by, instance)
	if owner:
		from frappe.desk.form.assign_to import add

		add({"doctype": "Issue", "name": issue.name, "assign_to": [owner], "description": issue.subject})
	return issue.name


def _update_issue(name, page, broken):
	issue = frappe.get_doc("Issue", name)
	before = _listed_targets(issue.description)
	after = {b["href"] for b in broken}
	if before == after:
		return
	issue.description = _description(page, broken)
	issue.subject = _subject(page)
	issue.save(ignore_permissions=True)
	issue.add_comment("Comment", _("Broken links: {0} new, {1} fixed.").format(len(after - before), len(before - after)))


def _listed_targets(description):
	"""The targets in an Issue's table, read with a parser: Frappe re-formats a Text Editor's HTML on
	save, so a text comparison would see a change on every sync and comment each time."""
	soup = BeautifulSoup(description or "", "html.parser")
	return {row.find_all("td")[1].a["href"] for row in soup.select("tbody tr") if len(row.find_all("td")) > 1 and row.find_all("td")[1].a}


def _close_issue(name, reason):
	issue = frappe.get_doc("Issue", name)
	issue.status = "Closed"
	issue.save(ignore_permissions=True)
	issue.add_comment("Comment", reason)


def _erpnext_user(bookstack_user_id, instance):
	if not bookstack_user_id:
		return None
	return frappe.db.get_value("Bookstack User", {"instance": instance, "bookstack_id": bookstack_user_id}, "erpnext_user")
