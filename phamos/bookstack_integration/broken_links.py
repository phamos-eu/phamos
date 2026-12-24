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
- written in that user's language, else in the site's
- updated when its list changes, with one comment only when links are new or fixed; closed with a
  comment when none are left or the page is no longer shown
"""

from __future__ import annotations

import re
from contextlib import contextmanager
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
# too. Only the job's own Issues are updated or closed: they name a page but no report type and no reporter.
# Not told by the subject, which people edit; the report type alone can be emptied in Desk.
_OWN = {
	"phriend_ref_doctype": REF_DOCTYPE,
	"phriend_ref_docname": ["is", "set"],
	"phriend_type": ["is", "not set"],
	"phriend_reported_by": ["is", "not set"],
}
_BOOKSTACK_PATH = re.compile(r"^/(books/|link/\d)")


def check_links(client, instance: str) -> int | str:
	"""Sync step "links" (after "content"): open, update or close the Issues of one instance.

	Returns the number of pages with broken links, or "off" without an Issue Project.
	"""
	project = frappe.db.get_value("Bookstack Configuration", instance, "issue_project")
	if not project:
		return "off"
	meta = frappe.get_meta("Issue")
	if not all(meta.has_field(field) for field in _OWN):
		# Phriend's setup adds its fields after migrate; without them an Issue can't be found again
		frappe.log_error(title="Bookstack broken links: Issue has no Phriend fields (Reported DocType/Document)")
		return "off"

	from phamos.web_profile import docs

	index = docs._load_link_index()  # fresh: the cached one is from before this sync
	known = _known_targets(instance)
	known["partial"] = _has_exclusions(instance)
	pages = _shown_pages(instance)
	found = 0
	for page in pages:
		owner = _erpnext_user(page.owned_by, instance)
		with _one_at_a_time(page.name, owner):
			broken = broken_links(page.html, index, known)
			found += bool(broken)
			issue = _open_issue(page.name)
			if broken and issue:
				_update_issue(issue, page, broken)
			elif broken:
				_create_issue(page, broken, project, owner)
			elif issue:
				_close_issue(issue, _("All links of this page work on the website now."))
	# pages that left the website (unpublished, deleted, draft) keep no open Issue
	shown = {p.name for p in pages}
	for issue in frappe.get_all("Issue", filters={**_OWN, "status": _OPEN},
			fields=["name", "phriend_ref_docname"]):
		if issue.phriend_ref_docname not in shown and _page_of_instance(issue.phriend_ref_docname, instance):
			owner = _erpnext_user(frappe.db.get_value("Bookstack Page", issue.phriend_ref_docname, "owned_by"), instance)
			with _one_at_a_time(issue.phriend_ref_docname, owner):
				_close_issue(issue.name, _("The page is no longer shown on the website."))
	return found


@contextmanager
def _one_at_a_time(page_name, owner):
	"""Write one page's Issue, in its owner's language. A page whose Issue can't be written must not
	stop the others: it is undone as a whole and logged, and the next sync tries it again."""
	from phamos.bookstack_integration.sync import _JOB_TIMEOUT

	language = frappe.local.lang
	frappe.db.savepoint("bookstack_broken_links")
	try:
		frappe.local.lang = _language(owner)
		yield
	except _JOB_TIMEOUT:
		raise
	except Exception:
		traceback = frappe.get_traceback()
		frappe.db.rollback(save_point="bookstack_broken_links")
		frappe.log_error(title=f"Bookstack broken links: {page_name}"[:140], message=traceback)
	finally:  # frappe.translate.print_language would not switch back after an error
		frappe.local.lang = language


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
	return f"[Docs] {_('Broken links')}: {page.title or page.slug}"[:140]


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
		f"<tr data-kind=\"{escape_html(b['kind'])}\"><td>{escape_html(b['text'])}</td><td><a href=\"{escape_html(b['href'])}\">{escape_html(b['href'])}</a></td>"
		f"<td>{escape_html(todo[b['kind']])}</td></tr>"
		for b in broken
	)
	# no <th>: Desk's editor doesn't know it and would show the three headings as one word
	head = "".join(f"<td><strong>{escape_html(title)}</strong></td>" for title in (_("Link text"), _("Points to"), _("What to do")))
	return (
		f"<p>{' · '.join(links)}</p>"
		f"<p>{escape_html(_('These links on the page lead nowhere or away from the website. The BookStack sync updates this list and closes the Issue when all links work.'))}</p>"
		f"<table><tbody><tr>{head}</tr>{rows}</tbody></table>"
	)


def _create_issue(page, broken, project, owner):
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
	if owner:
		_assign(issue, owner)
	return issue.name


def _assign(issue, owner):
	"""An owner who can't be assigned doesn't cost the page its Issue: it stays unassigned in the project."""
	from frappe.desk.form.assign_to import _add
	from frappe.share import add_docshare

	from phamos.bookstack_integration.sync import _JOB_TIMEOUT

	frappe.db.savepoint("bookstack_broken_links_assign")
	try:
		# A Bookstack User may start a sync without any rights on Issues: neither the assignment nor the
		# share it gives an owner who can't read Issues may depend on them.
		if not frappe.has_permission("Issue", doc=issue, user=owner) and not frappe.get_system_settings(
				"disable_document_sharing"):
			add_docshare("Issue", issue.name, owner, flags={"ignore_share_permission": True})
		_add({"doctype": "Issue", "name": issue.name, "assign_to": [owner], "description": issue.subject},
			ignore_permissions=True)
	except _JOB_TIMEOUT:
		raise
	except Exception:
		traceback = frappe.get_traceback()
		frappe.db.rollback(save_point="bookstack_broken_links_assign")
		frappe.log_error(title=f"Bookstack broken links: {issue.name} not assigned", message=traceback)


def _update_issue(name, page, broken):
	issue = frappe.get_doc("Issue", name)
	before = _listed(issue.description)
	after = {b["href"]: (b["text"], b["kind"]) for b in broken}
	if _same_list(before, after):
		return
	issue.description = _description(page, broken)  # the subject stays: someone may have renamed the Issue
	issue.save(ignore_permissions=True)
	new, fixed = len(after.keys() - before.keys()), len(before.keys() - after.keys())
	if new or fixed:  # another link text or "What to do" only refreshes the list
		issue.add_comment("Comment", _("Broken links: {0} new, {1} fixed.").format(new, fixed))


def _same_list(before, after):
	if before.keys() != after.keys():
		return False
	# A row without a kind was saved by a person in Desk (the editor drops it): leave their version
	# until a link is new or fixed.
	return all(kind is None or (text, kind) == after[href] for href, (text, kind) in before.items())


def _listed(description):
	"""{target: (link text, kind)} of an Issue's table, read with a parser: Frappe re-formats a Text
	Editor's HTML on save, so a text comparison would see a change on every sync and comment each time.
	The kind comes from the row's data-kind, not from "What to do": that text changes with the language
	of the owner."""
	listed = {}
	for row in BeautifulSoup(description or "", "html.parser").find_all("tr"):
		cells = row.find_all("td")  # the headings have no link
		if len(cells) > 1 and cells[1].a and cells[1].a.get("href"):
			listed[cells[1].a["href"]] = (" ".join(cells[0].get_text().split()), row.get("data-kind"))
	return listed


def _close_issue(name, reason):
	issue = frappe.get_doc("Issue", name)
	issue.status = "Closed"
	issue.save(ignore_permissions=True)
	issue.add_comment("Comment", reason)


def _erpnext_user(bookstack_user_id, instance):
	if not bookstack_user_id:
		return None
	return frappe.db.get_value("Bookstack User", {"instance": instance, "bookstack_id": bookstack_user_id}, "erpnext_user")


def _language(owner):
	"""Background jobs run in English whatever the site or the user is set to, so the language of the
	texts is chosen here: the page owner's, who gets the Issue, else the site's."""
	return (owner and frappe.db.get_value("User", owner, "language")) or frappe.db.get_default("lang") or "en"
