# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Module and app catalog of the configurator (phamos/phamos#2244).

The catalog lives in Implementation Module. Popularity is computed from our Implementations,
cached for an hour and never stored. The public only sees a relative label; staff also see the count.
"""

import frappe
from frappe import _

POPULARITY_CACHE_KEY = "phamos:configurator:popularity"
POPULARITY_CACHE_SECONDS = 60 * 60

# Share of Implementations with the module -> public label (checked from the top).
MOST_THRESHOLD = 0.5
OFTEN_THRESHOLD = 0.2
LABEL_MOST = "Chosen by most of our customers"
LABEL_OFTEN = "Often chosen"
LABEL_SOMETIMES = "Sometimes chosen"

STAFF_ROLES = ("phamos Implementation", "System Manager")
LANGUAGES = ("en", "de")


def _counts():
	"""{"total": Implementations not cancelled, "modules": {module: Implementations with it}}, cached."""
	data = frappe.cache.get_value(POPULARITY_CACHE_KEY, expires=True)  # expiring keys skip the per-request copy
	if data is None:
		# Same condition as below: an Implementation without a status counts in both.
		total = frappe.db.sql(
			"select count(*) from `tabImplementation` where ifnull(status, '') != 'Cancelled'")[0][0]
		rows = frappe.db.sql("""
			select item.module, count(distinct impl.name)
			from `tabImplementation Item` item
			join `tabImplementation` impl on impl.name = item.parent
			where item.parenttype = 'Implementation' and item.parentfield = 'modules'
				and ifnull(impl.status, '') != 'Cancelled' and ifnull(item.module, '') != ''
			group by item.module""")
		data = {"total": total, "modules": dict(rows)}
		frappe.cache.set_value(POPULARITY_CACHE_KEY, data, expires_in_sec=POPULARITY_CACHE_SECONDS)
	return data


def clear_popularity_cache():
	"""Forget the cached counts; the next call computes them again."""
	frappe.cache.delete_value(POPULARITY_CACHE_KEY)


def popularity(module):
	"""Share and count of the Implementations (not cancelled) that include ``module``."""
	data = _counts()
	count = data["modules"].get(module, 0)
	share = count / data["total"] if data["total"] else 0
	return frappe._dict(share=share, count=count)


def popularity_label(share):
	"""The public label for a share (English source text), or None when nobody chose the module."""
	if share >= MOST_THRESHOLD:
		return LABEL_MOST
	if share >= OFTEN_THRESHOLD:
		return LABEL_OFTEN
	if share > 0:
		return LABEL_SOMETIMES
	return None


def is_staff(user=None):
	"""True for logged-in users with "phamos Implementation" or System Manager; never for Guest."""
	user = user or frappe.session.user
	if user == "Guest":
		return False
	return bool(set(frappe.get_roles(user)) & set(STAFF_ROLES))


def _lang(lang):
	lang = (lang or "en").split("-")[0].lower()
	return lang if lang in LANGUAGES else "en"


def dependencies(module, lang):
	"""The modules ``module`` works best together with: [{module, strength, reason}] in ``lang``."""
	lang = _lang(lang)
	rows = frappe.get_all("Implementation Module Dependency",
		filters={"parenttype": "Implementation Module", "parentfield": "depends_on", "parent": module},
		fields=["module", "strength", "reason_en", "reason_de"], order_by="idx asc")
	return [frappe._dict(module=r.module, strength=r.strength, reason=r.get(f"reason_{lang}") or r.reason_en)
		for r in rows]


def get_catalog(lang="en"):
	"""Offered modules and apps, sorted by configurator_sort, then name, with texts in ``lang``.

	Counts and shares are only included for staff (see is_staff); everyone else gets the label only.
	"""
	lang = _lang(lang)
	staff = is_staff()
	modules = frappe.get_all("Implementation Module", filters={"offered_in_configurator": 1},
		fields=["name", "module_name", "kind", "app_name", "publisher", "repository_url",
			"configurator_sort", "short_description_en", "short_description_de"],
		order_by="configurator_sort asc, name asc")
	catalog = []
	for m in modules:
		pop = popularity(m.name)
		label = popularity_label(pop.share)
		entry = frappe._dict(
			name=m.name,
			title=_(m.module_name or m.name, lang=lang),
			kind=m.kind,
			kind_label=_(m.kind, lang=lang) if m.kind else None,
			app_name=m.app_name,
			publisher=m.publisher,
			repository_url=m.repository_url,
			short_description=m.get(f"short_description_{lang}") or m.short_description_en,
			dependencies=[dict(d, strength_label=_(d.strength, lang=lang)) for d in dependencies(m.name, lang)],
			popularity=_(label, lang=lang) if label else None,
		)
		if staff:
			entry.update(popularity_count=pop.count, popularity_share=pop.share)
		catalog.append(entry)
	return catalog
