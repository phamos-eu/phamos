# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Schema the Configurator adds to standard doctypes (#2247), created in code on ``after_migrate``. Idempotent.

Lead gets the follow-up consent of "Send to phamos". Lead already has the old top section "Phamos"
(fixture ``custom_phamos_section``); new fields on such doctypes go into that section rather than a second
"Implementation Specific" one (see phamos/marketing/setup.py and phamos/cockpits/setup.py for the convention).
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from phamos.marketing.attribution import source_doctype
from phamos.marketing.crm import ensure_lead_source
from phamos.marketing.defaults import LEAD_DIRECTION_FIELD, LEAD_SOURCE_DIRECTIONS

LEAD_SOURCE = "Configurator"
CONSENT_FIELD = "phamos_contact_consent"
CONSENT_ON_FIELD = "phamos_contact_consent_on"

LEAD_FIELDS = {
	"Lead": [
		{
			"fieldname": CONSENT_FIELD, "fieldtype": "Check", "label": "Consent to Follow-up Questions",
			"insert_after": "custom_status_comment_modified_date", "read_only": 1, "no_copy": 1, "default": "0",
			"module": "Configurator",
			"description": "The person agreed to follow-up questions for their quotation request.",
		},
		{
			"fieldname": CONSENT_ON_FIELD, "fieldtype": "Datetime", "label": "Consent Given On",
			"insert_after": CONSENT_FIELD, "read_only": 1, "no_copy": 1, "module": "Configurator",
			"description": "When the person last agreed. Set automatically.",
		},
	],
}


def after_install():
	"""A new site marks every patch as done without running it, so the starting devices are seeded here too (#2341).
	Not on every migrate: a device a System Manager deleted on purpose would come back."""
	from phamos.patches.v1_0.seed_configurator_devices import execute as seed_devices

	seed_devices()


def after_migrate():
	ensure_lead_fields()
	ensure_followup_templates()
	ensure_lead_source(LEAD_SOURCE)
	# phamos.marketing.setup sets the directions of existing sources only, and it runs before this hook.
	if frappe.db.has_column(source_doctype(), LEAD_DIRECTION_FIELD) and not frappe.db.get_value(
		source_doctype(), LEAD_SOURCE, LEAD_DIRECTION_FIELD
	):
		frappe.db.set_value(source_doctype(), LEAD_SOURCE, LEAD_DIRECTION_FIELD, LEAD_SOURCE_DIRECTIONS[LEAD_SOURCE],
			update_modified=False)


def ensure_lead_fields():
	# The old "Phamos" section is a fixture of this app; without it the fields would land after a missing field
	# and Frappe puts them at the end of the form, which is still correct, only less visible.
	create_custom_fields(LEAD_FIELDS, update=True)
	frappe.clear_cache(doctype="Lead")


# --- follow-up mails (#1787) ------------------------------------------------------------------------------------

DEFAULT_TEMPLATES = {
	kind: {lang: f"Configurator Follow-up {kind.title()} ({lang.upper()})" for lang in ("de", "en")}
	for kind in ("invite", "reminder", "thanks")
}

_FOOTER = {
	"en": '<p style="font-size:12px;color:#6b6b6b">Not now? <a href="{{ pause_link }}">Pause these questions</a>'
		' · <a href="{{ opt_out_link }}">No more follow-up questions</a></p>',
	"de": '<p style="font-size:12px;color:#6b6b6b">Gerade nicht? <a href="{{ pause_link }}">Fragen pausieren</a>'
		' · <a href="{{ opt_out_link }}">Keine weiteren Rückfragen</a></p>',
}
_AWAY = {
	"en": "{% if contact_back_on %}<p>{{ sales_contact | e }} is away until {{ contact_back_on }}. Your answers reach us"
		" anyway; {{ sales_contact | e }} will get back to you after that.</p>{% endif %}",
	"de": "{% if contact_back_on %}<p>{{ sales_contact | e }} ist bis {{ contact_back_on }} nicht im Büro. Ihre Antworten"
		" erreichen uns trotzdem; {{ sales_contact | e }} meldet sich danach bei Ihnen.</p>{% endif %}",
}
_SIGN = {"en": "<p>Best regards<br>{{ sales_contact | e }}</p>", "de": "<p>Viele Grüße<br>{{ sales_contact | e }}</p>"}
_PART = {
	"en": "{% if part_count > 1 %} (part {{ part }} of {{ part_count }}){% endif %}",
	"de": "{% if part_count > 1 %} (Teil {{ part }} von {{ part_count }}){% endif %}",
}

# The subject names the part when a set has several (#1791): "DATEV: 4 short questions for your quotation (part 1 of 5)".
# topic, questions and part_label come translated from send_mail; Email Template subjects hold 140 characters.
_PART_LABEL = "{% if part_label %} ({{ part_label }}){% endif %}"
SUBJECTS = {
	("invite", "en"): "{{ topic }}: {{ questions }} {{ purpose }}" + _PART_LABEL,
	("invite", "de"): "{{ topic }}: {{ questions }} {{ purpose }}" + _PART_LABEL,
	("reminder", "en"): "Reminder: {{ topic }}" + _PART_LABEL,
	("reminder", "de"): "Erinnerung: {{ topic }}" + _PART_LABEL,
}
# The subjects before; a template still on them gets the new one (patch followup_subjects_name_the_part).
OLD_SUBJECTS = {
	("invite", "en"): "{{ set_title }}: a few questions {{ purpose }}",
	("invite", "de"): "{{ set_title }}: ein paar Fragen {{ purpose }}",
	("reminder", "en"): "Reminder: {{ set_title }}",
	("reminder", "de"): "Erinnerung: {{ set_title }}",
}

TEMPLATE_TEXTS = {
	("invite", "en"): (
		SUBJECTS[("invite", "en")],
		"<p>Hello {{ contact | e }},</p>"
		'<p>{% if doc.question_set == "kickoff" %}thank you for your confirmation. Over the next weeks we would like to'
		" ask you a few short questions {{ purpose }}, about three minutes each, in the order you choose."
		"{% else %}here are the next questions {{ purpose }}: <b>{{ set_title }}</b>" + _PART["en"]
		+ ", about {{ minutes }} minutes.{% endif %}</p>"
		'<p><a href="{{ link }}">Open the questions</a></p>' + _AWAY["en"] + _SIGN["en"] + _FOOTER["en"],
	),
	("invite", "de"): (
		SUBJECTS[("invite", "de")],
		"<p>Hallo {{ contact | e }},</p>"
		'<p>{% if doc.question_set == "kickoff" %}vielen Dank für Ihre Bestätigung. In den nächsten Wochen würden wir'
		" Ihnen gern einige kurze Fragen {{ purpose }} stellen, jeweils etwa drei Minuten, in der Reihenfolge, die Sie"
		" wählen.{% else %}hier sind die nächsten Fragen {{ purpose }}: <b>{{ set_title }}</b>" + _PART["de"]
		+ ", etwa {{ minutes }} Minuten.{% endif %}</p>"
		'<p><a href="{{ link }}">Fragen öffnen</a></p>' + _AWAY["de"] + _SIGN["de"] + _FOOTER["de"],
	),
	("reminder", "en"): (
		SUBJECTS[("reminder", "en")],
		"<p>Hello {{ contact | e }},</p>"
		"<p>a short reminder of our questions {{ purpose }}: <b>{{ set_title }}</b>" + _PART["en"]
		+ ". It takes about {{ minutes }} minutes.</p>"
		'<p><a href="{{ link }}">Open the questions</a></p>' + _SIGN["en"] + _FOOTER["en"],
	),
	("reminder", "de"): (
		SUBJECTS[("reminder", "de")],
		"<p>Hallo {{ contact | e }},</p>"
		"<p>eine kurze Erinnerung an unsere Fragen {{ purpose }}: <b>{{ set_title }}</b>" + _PART["de"]
		+ ". Das dauert etwa {{ minutes }} Minuten.</p>"
		'<p><a href="{{ link }}">Fragen öffnen</a></p>' + _SIGN["de"] + _FOOTER["de"],
	),
	("thanks", "en"): (
		"Thank you for your answers",
		"<p>Hello {{ contact | e }},</p><p>thank you, you have answered all our questions. We will get back to you"
		" {{ purpose }}.</p>" + _AWAY["en"] + _SIGN["en"],
	),
	("thanks", "de"): (
		"Vielen Dank für Ihre Antworten",
		"<p>Hallo {{ contact | e }},</p><p>vielen Dank, Sie haben alle unsere Fragen beantwortet. Wir melden uns"
		" {{ purpose }} bei Ihnen.</p>" + _AWAY["de"] + _SIGN["de"],
	),
}


def ensure_followup_templates():
	"""Create the six Email Templates when missing and link empty settings to them.

	Not fixtures: Frappe re-imports a fixture whenever the app's file is newer than the record, which would
	overwrite the wording Sales changed in Desk. A changed default text here reaches existing sites only by hand.
	"""
	settings = frappe.get_single("Configurator Settings")
	changed = False
	for (kind, lang), (subject, html) in TEMPLATE_TEXTS.items():
		name = DEFAULT_TEMPLATES[kind][lang]
		if not frappe.db.exists("Email Template", name):
			frappe.get_doc({"doctype": "Email Template", "name": name, "subject": subject, "use_html": 1,
				"response_html": html}).insert(ignore_permissions=True)
		field = f"{kind}_template_{lang}"
		if not settings.get(field):
			settings.set(field, name)
			changed = True
	if changed:
		settings.flags.ignore_mandatory = True
		settings.save(ignore_permissions=True)
