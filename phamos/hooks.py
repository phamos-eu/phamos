from . import __version__ as app_version

app_name = "phamos"
app_title = "phamos GmbH"
app_publisher = "phamos.eu"
app_description = "Frappe/ERPNext custom app powering phamos.eu: cockpits, integrations and business processes for phamos GmbH."
app_email = "support@phamos.eu"
app_license = "AGPL-3.0"

required_apps = ["erpnext", "hrms"]

add_to_apps_screen = [
	# Ophice (#2069, #2070): where people "go to work"; the cockpits open inside it. Frappe's
	# "Default App" opens an app's first tile it shows. So Ophice is listed twice, and exactly one
	# of the two shows: here, first, while the start-page switch (#2077, Cockpit Settings) is on;
	# otherwise further down, so a site whose default app is already "phamos" keeps landing in the
	# Personal Cockpit after this release (review of the release).
	{
		"name": "ophice",
		"logo": "/assets/phamos/manifest/ophice-icon-192.png",
		"title": "Ophice",
		"route": "/ophice",
		"has_permission": "phamos.api.ophice.check_start_tile_permission",
	},
	{
		"name": "personal_cockpit",
		"logo": "/assets/phamos/manifest/personal-icon-192.png",
		"title": "Personal Cockpit",
		"route": "/personal-cockpit",
		"has_permission": "phamos.api.personal_cockpit.check_app_permission",
	},
	{
		"name": "human_resources_spa",
		"logo": "/assets/phamos/manifest/human-resources-icon-192.png",
		"title": "Human Resources",
		"route": "/human-resources-cockpit",
		"has_permission": "phamos.api.human_resources_spa.check_app_permission",
	},
	{
		"name": "sales_spa",
		"logo": "/assets/phamos/manifest/sales-icon-192.png",
		"title": "Sales",
		"route": "/sales-cockpit",
		"has_permission": "phamos.api.sales_spa.check_app_permission",
	},
	{
		"name": "project_management_spa",
		"logo": "/assets/phamos/manifest/project-management-icon-192.png",
		"title": "Project Management Cockpit",
		"route": "/project-management-cockpit",
		"has_permission": "phamos.api.project_management_spa.check_app_permission",
	},
	{
		"name": "accounting_spa",
		"logo": "/assets/phamos/manifest/accounting-icon-192.png",
		"title": "Accounting",
		"route": "/accounting-cockpit",
		"has_permission": "phamos.api.accounting_spa.check_app_permission",
	},
	{
		"name": "software_development_spa",
		"logo": "/assets/phamos/manifest/software-development-icon-192.png",
		"title": "Software Development",
		"route": "/software-development-cockpit",
		"has_permission": "phamos.api.software_development_spa.check_app_permission",
	},
	{
		"name": "general_management_spa",
		"logo": "/assets/phamos/manifest/general-management-icon-192.png",
		"title": "General Management",
		"route": "/general-management-cockpit",
		"has_permission": "phamos.api.general_management_spa.check_app_permission",
	},
	{
		"name": "team_cockpit",
		"logo": "/assets/phamos/manifest/team-icon-192.png",
		"title": "Team Cockpit",
		"route": "/team-cockpit",
		"has_permission": "phamos.api.team_cockpit.check_app_permission",
	},
	{
		"name": "scan",
		"logo": "/assets/phamos/manifest/scan-icon-192.png",
		"title": "Lead Scan",
		"route": "/scan",
		"has_permission": "phamos.api.scan.check_app_permission",
	},
	{
		"name": "implementation_cockpit",
		"logo": "/assets/phamos/manifest/implementation-icon-192.png",
		"title": "Implementation Cockpit",
		"route": "/implementation-cockpit",
		"has_permission": "phamos.api.implementation_cockpit.check_app_permission",
	},
	# Ophice while it is not the start page (see the first tile).
	{
		"name": "ophice_tile",
		"logo": "/assets/phamos/manifest/ophice-icon-192.png",
		"title": "Ophice",
		"route": "/ophice",
		"has_permission": "phamos.api.ophice.check_tile_permission",
	},
	# Not a cockpit: opens the Desk workspace (#2028). The cockpit switcher only offers routes in
	# spa_boot.COCKPITS; "Open in Cockpit" only takes tiles whose phamos.api.<name> module has a
	# CockpitConfig. Neither applies to this tile.
	{
		"name": "bookstack",
		"logo": "/assets/phamos/manifest/bookstack-icon-192.png",
		"title": "Bookstack",
		"route": "/app/bookstack",
		"has_permission": "phamos.bookstack_integration.api.check_app_permission",
	},
	# Never shown. Frappe 16 opens the tile named like the app when phamos is the Default App.
	{
		"name": "phamos",
		"logo": "/assets/phamos/manifest/personal-icon-192.png",
		"title": "phamos",
		"route": "/phamos_start",
		"has_permission": "phamos.setup.start_screen.never",
	},
]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = [
    "/assets/phamos/css/sales_order_kpi.css",
    "/assets/phamos/css/dark_mode_fix.css",
    "checklist_dialog.bundle.css",  # hashed, so a new version is not served from browser cache
    "item_grid_description.bundle.css",  # tall, editable description in item tables (#1858)
]
# app_include_js = "/assets/phamos/js/phamos.js"

app_include_js = [
    "https://code.highcharts.com/highcharts.js",
    "/assets/phamos/js/have_a_great_day.js",
    "/assets/phamos/js/custom_crm_activities.js",
    "/assets/phamos/js/hybrid_meeting_composer.js",
    "/assets/phamos/js/team_daily_schedule.js",
    "/assets/phamos/js/frappe_list_bulk_edit_override.js",  # Fixes null-label crash in bulk edit
    "/assets/phamos/js/json_field_formatter.js",  # JSON fields show text, not HTML (#2561)
    "checklist_dialog.bundle.js",  # Linked Checklists dialog (hashed bundle, see above)
    "web_profile_form.bundle.js",  # Web Profile forms: missing-translation hint, preview link
    "phriend.bundle.js",  # Phriend: screenshot + comment -> Issue (#1850)
]


# include js, css files in header of web template
# web_include_css = "/assets/phamos/css/phamos.css"
# web_include_js = "/assets/phamos/js/phamos.js"
# Web Profile pages (/de|en/people, ...); scoped to .wp-page / [data-wp-listing]. Bundled by
# `bench build` so the URLs carry a content hash and browsers never keep a stale copy.
web_include_css = ["web_profile.bundle.css"]
web_include_js = [
	"web_profile.bundle.js",
	# Phriend for Desk users on the website pages (#2104): a small loader; the ball loads only
	# when the server says Phriend is for the user
	"phriend_web.bundle.js",
	# "My configuration": modules collected while browsing, for the configurator (#2609)
	"web_configuration.bundle.js",
]

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "phamos/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
page_js = {
	"gitlab-issue-dashboard": "gitlab_integration/page/gitlab_issue_dashboard/gitlab_issue_dashboard_drilldown.js",
}

# include js in doctype views
doctype_js = {
	"Leave Application": "public/js/leave_application.js",  # calendar status (milestone 68)
	"Project" : "public/js/project.js",
	"Issue" : [
		"public/js/issue.js",
		"public/js/phriend_issue.js",  # Phriend reports: screenshot, Create GitLab Issue (#1850)
		"public/js/issue_drafts.js",  # the Issue Assistant's e-mail drafts: review and send (#2229)
	],
	"Sales Order": "public/js/sales_order.js",
	# configurator_answers.js: what the prospect answered in the configurator (#2561)
	"Lead": ["public/js/lead.js", "public/js/configurator_answers.js"],
	"Opportunity": "public/js/configurator_answers.js",
	# estimate_range_chart.js: the hour ranges as a chart, also in the report "Estimates by Module" (#2588)
	"Implementation Configuration": ["public/js/configurator_answers.js", "public/js/estimate_range_chart.js"],
	"Job Applicant": "public/js/job_applicant.js",
	"Job Opening": "public/js/job_opening.js",
    "Timesheet":"public/js/timesheet.js",
    "Email Account": "public/js/mailcow_email_account.js",
    "Event": "public/js/event.js",
    "Appointment": "public/js/appointment.js",
    "Sales Invoice": "public/js/sales_invoice.js",
    # party_account.js before customer.js / supplier.js: they call phamos.party_account (#1529)
    "Customer": ["public/js/party_account.js", "public/js/customer.js"],
    "Supplier": ["public/js/party_account.js", "public/js/supplier.js"],
    "Department": "public/js/department.js",  # Event Schedule mailbox filter (#1949)
    "Delivery Note": "public/js/delivery_note.js",

}

doctype_list_js = {
    "Accounting Receipt": "public/js/accounting_receipt_list.js",
    "Monthly Implementation Summary": "public/js/monthly_implementation_summary_list.js",
}

override_doctype_class = {
	"Job Applicant": "phamos.events.job_applicant.CustomJobApplicant"
}

website_route_rules = [
    {"from_route": "/schedule_interview/<name>", "to_route": "schedule_interview"},
    {"from_route": "/ophice", "to_route": "ophice"},
    {"from_route": "/ophice/<path:app_path>", "to_route": "ophice"},
    {"from_route": "/personal-cockpit", "to_route": "personal_cockpit"},
    {"from_route": "/personal-cockpit/<path:app_path>", "to_route": "personal_cockpit"},
    {"from_route": "/human-resources-cockpit", "to_route": "human_resources_spa"},
    {"from_route": "/human-resources-cockpit/<path:app_path>", "to_route": "human_resources_spa"},
    {"from_route": "/sales-cockpit", "to_route": "sales_spa"},
    {"from_route": "/sales-cockpit/<path:app_path>", "to_route": "sales_spa"},
    {"from_route": "/project-management-cockpit", "to_route": "project_management_spa"},
    {"from_route": "/project-management-cockpit/<path:app_path>", "to_route": "project_management_spa"},
    {"from_route": "/accounting-cockpit", "to_route": "accounting_spa"},
    {"from_route": "/accounting-cockpit/<path:app_path>", "to_route": "accounting_spa"},
    {"from_route": "/software-development-cockpit", "to_route": "software_development_spa"},
    {"from_route": "/software-development-cockpit/<path:app_path>", "to_route": "software_development_spa"},
    {"from_route": "/general-management-cockpit", "to_route": "general_management_spa"},
    {"from_route": "/general-management-cockpit/<path:app_path>", "to_route": "general_management_spa"},
    {"from_route": "/team-cockpit", "to_route": "team_cockpit"},
    {"from_route": "/team-cockpit/<path:app_path>", "to_route": "team_cockpit"},
    {"from_route": "/implementation-cockpit", "to_route": "implementation_cockpit"},
    {"from_route": "/implementation-cockpit/<path:app_path>", "to_route": "implementation_cockpit"},
    {"from_route": "/scan", "to_route": "scan"},
    {"from_route": "/scan/<path:app_path>", "to_route": "scan"},
]

# Web Profile sections (phamos/phamos#1492): one listing + one profile page per section and
# language, served by www/web_profile/{listing,profile}. Keep in sync with web_profile/sections.py.
_WEB_PROFILE_SLUGS = {
    "people": {"en": "people", "de": "personen"},
    "departments": {"en": "departments", "de": "abteilungen"},
    "teams": {"en": "teams", "de": "teams"},
    "modules": {"en": "modules", "de": "module"},
    "implementations": {"en": "implementations", "de": "implementierungen"},
    "industries": {"en": "industries", "de": "branchen"},
    "customers": {"en": "customers", "de": "kunden"},
    "partners": {"en": "partners", "de": "partner"},
    "events": {"en": "events", "de": "veranstaltungen"},  # Marketing Content (phamos.web_profile.events)
}
for _section, _slugs in _WEB_PROFILE_SLUGS.items():
    for _lang, _slug in _slugs.items():
        website_route_rules += [
            {"from_route": f"/{_lang}/{_slug}", "to_route": "web_profile/listing",
             "defaults": {"section": _section, "lang": _lang}},
            {"from_route": f"/{_lang}/{_slug}/<slug>", "to_route": "web_profile/profile",
             "defaults": {"section": _section, "lang": _lang}},
        ]
# Documentation from BookStack (phamos/phamos#2005, #2044). The text is German; the English pages
# show it with English navigation until it is translated. Keep in sync with web_profile/docs.py.
for _lang, _slug in {"de": "dokumentation", "en": "documentation"}.items():
    website_route_rules += [
        {"from_route": f"/{_lang}/{_slug}", "to_route": "documentation/index", "defaults": {"lang": _lang}},
        # before <book_slug>, which would catch it (#2046)
        {"from_route": f"/{_lang}/{_slug}/" + {"de": "suche", "en": "search"}[_lang], "to_route": "documentation/search",
         "defaults": {"lang": _lang}},
        {"from_route": f"/{_lang}/{_slug}/<book_slug>", "to_route": "documentation/book", "defaults": {"lang": _lang}},
        {"from_route": f"/{_lang}/{_slug}/<book_slug>/<page_slug>", "to_route": "documentation/page",
         "defaults": {"lang": _lang}},
    ]
# Landing page of the newsletter double opt-in (Email Group "welcome_url", Marketing Content).
SUBSCRIPTION_CONFIRMED_ROUTES = {"de": "de/anmeldung-bestaetigt", "en": "en/subscription-confirmed"}
for _lang, _route in SUBSCRIPTION_CONFIRMED_ROUTES.items():
    website_route_rules.append({"from_route": f"/{_route}", "to_route": "web_profile/subscribed",
        "defaults": {"section": "events", "lang": _lang}})
# Configurator (phamos/phamos#2246): a guest SPA, the language comes from the path.
CONFIGURATOR_ROUTES = {"de": "de/konfigurator", "en": "en/configurator"}
for _lang, _route in CONFIGURATOR_ROUTES.items():
    website_route_rules.append({"from_route": f"/{_route}", "to_route": "configurator", "defaults": {"lang": _lang}})
# Old URLs of the sections are redirected with Website Route Redirect records (Website Settings)
# when a section goes live, not in code (phamos/phamos#1492).

# The HR cockpit used to live at /hr-cockpit; keep old links (Raven messages, bookmarks) working.
# /hr_spa was its www page path; servers keep a stale built hr_spa.html there, which would
# otherwise render without boot data.
website_redirects = [
    {"source": r"/hr-cockpit(/.*)?", "target": r"/human-resources-cockpit\1"},
    {"source": "/hr_spa", "target": "/human-resources-cockpit"},
]


# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

get_website_user_home_page = "phamos.website.get_website_user_home_page"

on_login = ["phamos.website.on_login"]

# Phriend: whether the ball shows up for this user (#1850)
boot_session = [
	"phamos.phriend.boot.boot_session",
	"phamos.setup.start_screen.boot_session",  # one tile per cockpit on Frappe 16
]

update_website_context = [
    "phamos.website.update_website_context",
    "phamos.web_profile.chrome.update_website_context",  # language-aware navbar/footer, DIN 5008 footer
]

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
#	"methods": "phamos.utils.jinja_methods",
#	"filters": "phamos.utils.jinja_filters"
# }
jinja = {
	# print format "Configuration Summary" (#2247)
	"methods": [
		"phamos.configurator.summary.configurator_summary",
		# print format "Configuration Revision Summary" (#2269)
		"phamos.configurator.revisions.revision_summary",
	],
}

# Installation
# ------------

before_install = "phamos.install.before_install"
after_install = [
	"phamos.setup.ops_inbox.ensure_ops_inbox_setup",
	"phamos.cockpits.setup.after_install",  # Cockpit Settings defaults: colours, glow (#1933)
	"phamos.configurator.setup.after_install",  # the starting devices of "Hardware and devices" (#2341)
	"phamos.setup.timesheet_activity_type.after_install",  # Fallback Activity Type "Execution" (#2409)
]

after_migrate = [
	"phamos.phriend.setup.after_migrate",  # Phriend fields on Issue, default settings (#1850)
	"phamos.phriend.page_guide.after_migrate",  # what each Desk page is, for Phriend's questions
	"phamos.setup.ops_inbox.ensure_ops_inbox_setup",
	"phamos.web_profile.setup.after_migrate",  # Web Page "Language" / "Translation Of" fields
	"phamos.cockpits.setup.after_migrate",  # ToDo fields (#1553), Task Owner on Task (#1751), Team on Issue and Task (#1955)
	"phamos.setup.accounting_receipt.ensure_accounting_receipt_setup",  # AI Accountant role, user, bot
	"phamos.setup.issue_assistant.after_migrate",  # Issue Assistant role, user, bot, agent, Customer switch (#2111)
	"phamos.marketing.setup.after_migrate",  # Lead Source "Event" for event registrations
	"phamos.api.issue_chat.add_raven_indexes",  # record chats look channels up by record (#1794)
	"phamos.setup.event_schedule.ensure_event_schedule_fields",  # Event Schedule on Department (#1949)
	"phamos.setup.item_grid.after_migrate",  # description column in item tables (#1858)
	"phamos.setup.general_management.after_migrate",  # General Management Cockpit role and rights (#1946)
	"phamos.setup.contracts.after_migrate",  # Contract Type on Contract, AVV and NDA (#2148)
	"phamos.setup.implementation_cockpit.after_migrate",  # Implementation Cockpit role (#1671)
	"phamos.setup.issue_chat_card.after_migrate",  # fields on the Issue chat's card (#2234)
	"phamos.configurator.setup.after_migrate",  # follow-up consent on Lead, Lead Source "Configurator" (#2247)
	"phamos.setup.timesheet_working_mode.after_migrate",  # Working Mode on the Timesheet row (#2408)
	"phamos.setup.activity_cost_privacy.after_migrate",  # costing rates: permlevel 1, Activity Cost for HR/Accounts (#2411)
	"phamos.setup.employee_supplier.ensure_employee_supplier_field",  # Supplier on Employee (#2296)
	"phamos.setup.version_16.after_migrate",  # lead sources, campaigns and interview rounds after the upgrade
	"phamos.setup.newsletter_field.ensure_newsletter_field",  # only where Newsletter is installed
	"phamos.setup.carried_fields.ensure_carried_fields",  # fields once made in the UI (#2523)
	"phamos.data_protection.scan.scan_after_update",  # new doctypes appear in the register's scan, if switched on (#2538)
]

# After another app was installed on the site.
after_app_install = [
	"phamos.data_protection.scan.scan_after_update",  # as after an update (#2538)
	"phamos.setup.newsletter_field.ensure_newsletter_field",  # Newsletter added after this app (#2601)
]

# What this app suggests for the data protection register of its site; added by a person with one click (#2539).
data_protection_suggestions = ["phamos.setup.data_protection_suggestions.suggestions"]

# Uninstallation
# ------------

# before_uninstall = "phamos.install.before_uninstall"
# after_uninstall = "phamos.uninstall.after_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "phamos.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
#	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
#	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Personal Cockpit records are private, System Managers included (#1556, #1771); so are the
# Version rows of an idea. Ideas handed in for a vote are readable by everyone (#1842).
permission_query_conditions = {
	"Focus Session": "phamos.cockpits.permissions.focus_session_query",
	"ToDo Challenge": "phamos.cockpits.permissions.todo_challenge_query",
	"Day Plan": "phamos.cockpits.permissions.day_plan_query",
	"Idea": "phamos.cockpits.permissions.idea_query",
	"Idea Writing Session": "phamos.cockpits.permissions.idea_writing_session_query",
	"Idea Vote": "phamos.cockpits.permissions.idea_vote_query",
	"Version": "phamos.cockpits.permissions.version_query",
	# trainers see only the Issue Assistant's skills (#2225)
	"AI Skill": "phamos.ai_agents.permissions.ai_skill_query",
	"AI Agent Run": "phamos.ai_agents.permissions.ai_agent_run_query",
	"Calendar Access Request": "phamos.mailcow_integration.doctype.calendar_access_request.calendar_access_request.get_permission_query_conditions",
	# An estimate is for its author only, and so are its lines: Frappe lists child rows without the parent's rule (#2570).
	"Estimate": "phamos.configurator.estimates.estimate_query",
	"Estimate Line": "phamos.configurator.estimates.estimate_line_query",
}

has_permission = {
	"Focus Session": "phamos.cockpits.permissions.focus_session_has_permission",
	"ToDo Challenge": "phamos.cockpits.permissions.todo_challenge_has_permission",
	"Day Plan": "phamos.cockpits.permissions.day_plan_has_permission",
	"Idea": "phamos.cockpits.permissions.idea_has_permission",
	"Idea Writing Session": "phamos.cockpits.permissions.idea_writing_session_has_permission",
	"Idea Vote": "phamos.cockpits.permissions.idea_vote_has_permission",
	"Version": "phamos.cockpits.permissions.version_has_permission",
	"AI Skill": "phamos.ai_agents.permissions.ai_skill_has_permission",
	"AI Agent Run": "phamos.ai_agents.permissions.ai_agent_run_has_permission",
	"Calendar Access Request": "phamos.mailcow_integration.doctype.calendar_access_request.calendar_access_request.has_permission",
	"Estimate": "phamos.configurator.estimates.estimate_has_permission",
}

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
#	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
#	"*": {
#		"on_update": "method",
#		"on_cancel": "method",
#		"on_trash": "method"
#	}
# }

# Raven opens its Issue links in the matching cockpit instead of Desk (#1614).
raven_document_link_override = "phamos.api.issue_chat.document_link"

doc_events = {
	# Ophice channel spaces (#2415): deleting a Raven channel frees the spaces that show it.
	"Raven Channel": {
		"validate": "phamos.api.issue_chat.guard_receipt_channel",
		"on_trash": "phamos.api.ophice_channel.on_channel_trash",
	},
	# Ophice's fog of war (#2090): what someone has discovered goes when they leave.
	"User": {
		"on_update": "phamos.api.ophice_fog.on_user_update",
		"on_trash": "phamos.api.ophice_fog.on_user_trash",
	},
	# Configurator follow-ups (#1787): Sent may start the chain, Won / Lost / Cancelled end it.
	"Implementation Configuration": {
		"on_update": "phamos.configurator.followups.engine.on_configuration_update",
	},
	# Personal Cockpit: closed-on stamp, reschedule count, per-user refresh (#1553).
	"ToDo": {
		"before_insert": "phamos.cockpits.todo_hooks.before_insert",
		"validate": "phamos.cockpits.todo_hooks.validate",
		"on_update": [
			"phamos.cockpits.todo_hooks.on_update",
			# New assignees of an Issue join its Raven chat (#1614).
			"phamos.api.issue_chat.sync_assignee",
			# Closing or rescheduling a checklist item's ToDo updates the item (#1625).
			"phamos.phamos.doctype.checklist.checklist_assignment.sync_item_from_todo",
			# A person changing the Issue Assistant's assignment is a correction (#2225).
			"phamos.ai_agents.agents.issue_feedback.on_todo_update",
		],
		"on_trash": [
			"phamos.cockpits.todo_hooks.on_trash",
			"phamos.phamos.doctype.checklist.checklist_assignment.clear_item_todo_link",
		],
	},
	# Personal Cockpit check-ins: live updates to the employee's own user (#1571). Never fires
	# on sites without HRMS, since the doctype does not exist there.
	"Employee Checkin": {
		"on_update": "phamos.cockpits.checkin_hooks.on_update",
		"on_trash": "phamos.cockpits.checkin_hooks.on_trash",
	},
	# Leave Applications as all-day events in the employee's own calendar (milestone 68, Phase 2).
	# Never fires on sites without HRMS. on_update also runs on insert and before on_submit.
	"Leave Application": {
		"validate": "phamos.phamos.hr.leave_cover.validate_cover",  # "Covered by" (#1714)
		"on_update": "phamos.phamos.hr.leave_calendar.sync_leave_event",
		"on_submit": "phamos.phamos.hr.leave_calendar.sync_leave_event",
		"on_cancel": "phamos.phamos.hr.leave_calendar.sync_leave_event",
		"on_trash": "phamos.phamos.hr.leave_calendar.remove_leave_event",
	},
	"Event": {
		# on_update also runs after insert; an after_insert hook here pushed every new Event twice.
		"on_update": "phamos.mailcow_integration.caldav.sync_event.on_upsert",
		"on_trash": "phamos.mailcow_integration.caldav.sync_event.on_delete",
	},
    "Team": {
        "validate": "phamos.events.team_daily_schedule.validate_schedule_rows",
        "after_save": "phamos.phamos.doctype.team.team.create_team_capacity_ledger_entry",
        "after_insert": "phamos.events.team_daily_schedule.sync_events_from_parent",
        "on_update": [
            "phamos.events.team_daily_schedule.sync_events_from_parent",
            "phamos.web_profile.mirror.push_to_profiles",
            # the team chat's members follow the team (#1978)
            "phamos.cockpits.team_chat.on_team_update",
            # its Ophice spaces' owners follow the lead and co-lead (#2436)
            "phamos.api.ophice_spaces.on_record_update",
            # who sees the team's calendar follows its members (#2482)
            "phamos.api.group_calendars.on_record_update",
        ],
        "on_trash": [
            "phamos.events.team_daily_schedule.cleanup_events_on_parent_trash",
            "phamos.api.group_calendars.on_record_trash",
        ],
    },
    # a team's chat is for the team's people only (#1978)
    "Raven Channel Member": {
        "before_insert": "phamos.cockpits.team_chat.check_channel_member",
    },
    "Communication": {
        "on_update": "phamos.events.communication.copy_attachments_to_reference_doc"
    },
    "Lead Data": {
        "after_insert": "phamos.events.lead_data.notify_lead_data_created_via_raven_dm"
    },
	# Status changes and conversions show up in the record chats; closing archives them (#1621, #1622).
	"Issue": {
		"on_update": [
			# a new card in the chat when a field on it changes (#2234); before the chat may be archived
			"phamos.api.issue_chat.post_card_on_change",
			"phamos.api.issue_chat.on_record_update",
			# the Issue Assistant learns from people correcting it (#2225)
			"phamos.ai_agents.agents.issue_feedback.on_issue_update",
		],
		# the Issue Assistant's first look at a new Issue, in the background (#2111)
		"after_insert": "phamos.ai_agents.agents.issue.on_issue_insert",
		# "Duplicate of" points to the original, never to itself or to another duplicate (#2316)
		"validate": "phamos.phriend.duplicates.validate_duplicate_of",
		# the Issue Assistant's unsent e-mail drafts go with the Issue (#2229)
		"on_trash": [
			"phamos.ai_agents.agents.issue_drafts.on_issue_trash",
			# Phriend's question feedback stays, unlinked (phamos.phriend.question_feedback)
			"phamos.phriend.question_feedback.on_issue_trash",
		],
	},
	"Task": {
		"after_insert": "phamos.api.issue_chat.on_task_insert",
		# Status changes show up in the Task chat; Completed / Cancelled archive it (#1779).
		"on_update": "phamos.api.issue_chat.on_record_update",
	},
    "Raven Poll Vote": {
		# the first vote by someone who may write the Issue answers the assistant's question (#2232)
		"after_insert": "phamos.ai_agents.agents.issue_polls.on_poll_vote",
	},
    # Reactions go live to the chats on the map (#2476); taking one back is Raven's own hook below.
    "Raven Message Reaction": {
        "after_insert": "phamos.api.ophice_channel.on_reaction_insert",
    },
    "Raven Message": {
		# Mentioned people join the record chat before Raven notifies them (#1620), and are
		# assigned to the record once the message is saved (#1784).
		"validate": "phamos.api.issue_chat.add_mentioned_members",
		"after_insert": [
			"phamos.api.issue_chat.keep_mention_unread",
			"phamos.api.issue_chat.assign_mentioned",
			"phamos.events.raven_bot.handle_lead_option_reply",
			# staff address the Issue Assistant in an Issue chat (#2116)
			"phamos.ai_agents.agents.issue_chat_answer.on_raven_message",
			# channel spaces on the Ophice map: a channel's messages to the map
			"phamos.api.ophice_channel.on_raven_message",
			# test people answer in a cockpit chat (local trials only, site config)
			"phamos.cockpits.cockpit_chat.on_raven_message",
		],
	},
    "Account": {"on_update": "phamos.accounting.expense_accounts.clear_account_cache"},
    "Purchase Invoice": {"on_submit": "phamos.accounting.library.learn_from_purchase_invoice"},
    "Accounting Receipt": {
        "after_insert": [
            "phamos.phamos.doctype.accounting_receipt.accounting_receipt.sync_attachment_from_files",
            "phamos.phamos.doctype.accounting_receipt.mistral_pdf.run_auto_extract_if_attachment",
        ],
        # Status changes show up in the receipt's chat; Paid / Cancelled archive it (#2300).
        "on_update": "phamos.api.issue_chat.on_record_update",
    },
    "Timesheet": {
        # MIS of the running month fills up as timesheets are saved (draft), submitted or cancelled
        "on_update": "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.refresh_mis_on_timesheet_save",
        "on_submit": "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.refresh_mis_hours_on_timesheet_change",
        "on_cancel": "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.refresh_mis_hours_on_timesheet_change",
        # a deleted draft Timesheet leaves the running month's Draft MIS (else its row blocks the delete)
        "on_trash": "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.refresh_mis_on_timesheet_trash",
    },
    "Delivery Note": {
        "on_submit": "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.update_mis_timesheets_on_delivery_note_submit",
        "on_update_after_submit": "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.sync_mis_status_for_source_doc",
        "on_cancel": [
            "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.clear_timesheet_stamps_on_delivery_note_cancel",
            "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.sync_mis_status_for_source_doc",
        ],
        "on_trash": "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.clear_links_on_delivery_note_trash",
    },
    # Event tickets: Attendee links and payment status (phamos.marketing.billing). Only on_change: it runs
    # once after every save, submit and cancel, and payments reach an invoice through db_set, which runs
    # on_change too. Hooking on_submit etc. as well ran the handler twice (phamos/phamos#1706).
    "Sales Invoice": {
        "on_submit": "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.sync_mis_status_for_source_doc",
        "on_update_after_submit": "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.sync_mis_status_for_source_doc",
        "on_cancel": "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.sync_mis_status_for_source_doc",
        "on_change": "phamos.marketing.billing.on_sales_invoice_change",
        "on_trash": "phamos.marketing.billing.on_sales_invoice_trash",
    },
    "Sales Order": {
        "validate": "phamos.marketing.billing.validate_sales_order",
        "on_update": "phamos.marketing.billing.on_sales_order_update",
        "on_submit": ["phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.sync_mis_status_for_source_doc", "phamos.marketing.billing.on_sales_order_submit"],
        "on_update_after_submit": "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.sync_mis_status_for_source_doc",
        "on_cancel": ["phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.sync_mis_status_for_source_doc", "phamos.marketing.billing.on_sales_order_cancel"],
        "on_trash": "phamos.marketing.billing.on_sales_order_cancel",
    },
    "Payment Entry": {
        "on_submit": "phamos.marketing.billing.on_payment_entry_change",
        "on_cancel": "phamos.marketing.billing.on_payment_entry_change",
    },
    # Seats left and sale state are cached with the event items: refresh them when attendees change.
    "Attendee": {
        "after_insert": "phamos.web_profile.sections.clear_events",
        "on_update": "phamos.web_profile.sections.clear_events",
        "on_trash": "phamos.web_profile.sections.clear_events",
    },
    "Lead": {
        "before_insert": "phamos.marketing.billing.lead_before_insert",
        # Inbound / Outbound: from the Lead Source, Inbound for website and email leads (#574)
        "before_validate": "phamos.marketing.crm.lead_set_direction",
    },
    "Customer": {
        # Debtor account when "Create Automatically and Require" is on (#1529)
        "before_validate": "phamos.accounting.party_account.ensure_party_accounts",
        "on_update": [
            "phamos.gitlab_integration.gitlab_group_utils.update_gitlab_avatar_on_customer",
            "phamos.web_profile.mirror.push_to_profiles",
        ]
    },
    # a published GitLab Release sets the planned Implementation Release to Released (#1986)
    "GitLab Release": {
        "on_update": "phamos.phamos.doctype.implementation_release.implementation_release.link_published_release",
    },
    "Implementation": {
        "on_update": [
            "phamos.phamos.doctype.timesheet_record.timesheet_record.sync_implementation_time_limit_summary_on_save",
            "phamos.web_profile.mirror.push_to_profiles",
            # direct edits of agreed plan values wait for the customer's confirmation (#1971)
            "phamos.phamos.doctype.implementation_change.implementation_change.record_direct_edits",
            # its Ophice spaces' owners follow the account manager (#2436)
            "phamos.api.ophice_spaces.on_record_update",
            # a completed or cancelled Implementation's chat is archived (#2475)
            "phamos.cockpits.cockpit_chat.on_implementation_update",
        ],
    },
    "Implementation Release": {
        "on_update": "phamos.phamos.doctype.implementation_change.implementation_change.record_direct_edits",
    },
    "Implementation Feature": {
        "on_update": "phamos.phamos.doctype.implementation_change.implementation_change.record_direct_edits",
        "after_insert": "phamos.phamos.doctype.implementation_change.implementation_change.record_feature_added",
    },
    # Activity Cost from the contract that applies today, while the switch is on (#2411)
    "Employment Contract": {
        "on_submit": "phamos.phamos.activity_cost.on_contract_change",
        "on_cancel": "phamos.phamos.activity_cost.on_contract_change",
        "on_update_after_submit": "phamos.phamos.activity_cost.on_contract_change",
    },
    # Mirror facts onto the Web Profiles (phamos/phamos#1492).
    "Employee": {
        "on_update": [
            "phamos.web_profile.mirror.push_to_profiles",
            # Employment Contract: a leaver's open contract ends on the relieving date (#1596)
            "phamos.phamos.doctype.employment_contract.employment_contract.cap_contracts_at_relieving_date",
            # the calendars of their team and department (#2482)
            "phamos.api.group_calendars.on_employee_update",
        ]
    },
    "Contact": {"on_update": "phamos.web_profile.mirror.push_to_profiles"},
    "Supplier": {
        # Creditor account when "Create Automatically and Require" is on (#1529)
        "before_validate": "phamos.accounting.party_account.ensure_party_accounts",
        "on_update": "phamos.web_profile.mirror.push_to_profiles",
    },
    "Sales Partner": {"on_update": "phamos.web_profile.mirror.push_to_profiles"},
    "Workspace": {"on_update": "phamos.web_profile.mirror.push_to_profiles"},
    "Department": {
        "on_update": [
            "phamos.web_profile.mirror.push_to_profiles",
            # Event Schedule (phamos/setup/event_schedule.py, #1949), synced like Team's.
            "phamos.events.team_daily_schedule.sync_events_from_parent",
            "phamos.api.group_calendars.on_record_update",
        ],
        "validate": [
            "phamos.events.team_daily_schedule.validate_schedule_rows",
            "phamos.api.group_calendars.check_mailbox",
        ],
        "on_trash": [
            "phamos.events.team_daily_schedule.cleanup_events_on_parent_trash",
            "phamos.api.group_calendars.on_record_trash",
        ],
    },
    # Shared calendar (#2482): a mailbox that is connected now can share, or be shared with
    "Mailcow DAV Password": {"on_update": "phamos.api.group_calendars.on_connection_update"},
    "Mailcow Settings": {"on_update": "phamos.api.calendar_access.on_settings_update"},
    "Implementation Module": {"on_update": "phamos.web_profile.mirror.push_to_profiles"},
    "Interview Feedback": {
        "on_update": "phamos.phamos.hr.interview_summary.trigger_interview_summary",
        "on_submit": "phamos.phamos.hr.interview_summary.trigger_interview_summary",
        "on_cancel": "phamos.phamos.hr.interview_summary.trigger_interview_summary",
    },
    "GitLab Issue": {
        "on_trash": [
            "phamos.gitlab_integration.label_ledger.delete_issue_label_ledger",
            "phamos.gitlab_integration.milestone_ledger.delete_issue_milestone_ledger",
        ],
    },
    "Timesheet Record": {
        # Personal Cockpit timer: live updates to the employee's own user (#1572).
        "on_change": "phamos.cockpits.timer_hooks.on_change",
        "on_trash": "phamos.cockpits.timer_hooks.on_trash",
        "on_submit": [
            "phamos.cockpits.timer_hooks.count_on_todo",  # the ToDo's actual minutes (#2495)
            "phamos.gitlab_integration.gitlab_utils.sync_touch_time_on_timesheet_change",
            "phamos.gitlab_integration.gitlab_utils.sync_cycle_time_start_on_timesheet_change",
        ],
        "on_cancel": [
            "phamos.cockpits.timer_hooks.count_on_todo",
            "phamos.gitlab_integration.gitlab_utils.sync_touch_time_on_timesheet_change",
            "phamos.gitlab_integration.gitlab_utils.sync_cycle_time_start_on_timesheet_change",
        ],
    },
}


# Scheduled Tasks
# ---------------
# In your_app/hooks.py

# your_app/hooks.py

fixtures = [
    {"dt": "Role", "filters": [
        [
            "name", "in", [
                "Bookstack User",
                "Bookstack Manager",
                "Ophice Map Editor",
            ]
        ]
    ]},
    {"dt": "Scheduled Job Type", "filters": [
        [
            "name", "in", [
                "mattermost_daily_thread.create_mattermost_thread",
                "raven_daily_thread.create_raven_thread",
            ]
        ]
    ]},
    {"dt": "Custom Field", "filters": [
        [
            "module", "=", "Phamos"
        ],
        # phamos.setup.carried_fields looks after these (#2523). As fixtures they would overwrite
        # the site's settings on every migrate, and the export would write its DATEV address here.
        [
            "name", "not in", [
                "Customer-invoice_to",
                "Lead-customer_group",
                "Lead-tax_category",
                "Newsletter-custom_marketing_content",  # phamos.setup.newsletter_field
                "Opportunity-custom_implementation",
                "Project-contact_email",
                "Project-contact_person",
                "Project-custom_active_phase",
                "Project-custom_gitlab_project_url",
                "Project-custom_implementation",
                "Project-custom_project_phases",
                "Project-percent_billable",
                "Project-planned_hours",
                "Project-project_owner",
                "Project-task_in_timesheet_record",
                "Quotation Item-positionsart",
                "Quotation-custom_implementation",
                "Quotation-project",
                "Sales Invoice-an_datev_übertragen",
                "Sales Invoice-custom_no_remarks",
                "Sales Invoice-custom_performance_period",
                "Sales Invoice-datev_email",
                "Sales Invoice-invoice_to",
                "Sales Invoice-sent_to_customer",
                "Sales Order-service_end",
                "Sales Order-service_start",
                "Sales Order-verantwortung_bei",
                "Sales Order-wird_erledigt_durch",
                "Timesheet-project_owner",
            ]
        ]
    ]},
    {"dt": "Property Setter", "filters": [
        [
            "module", "=", "Phamos"
        ]
    ]},
    {"dt": "Email Template", "filters": [
        [
            "name", "in", ["Interview Confirmation", "Event Subscription Confirmation"]
        ]
    ]}
]

scheduler_events = {
    # BookStack (#2004): on the long queue, a first copy of a big book takes minutes
    "hourly_long": [
        # keep the website copy of published books fresh
        "phamos.bookstack_integration.sync.sync_published_content",
    ],
    "daily_long": [
        "phamos.bookstack_integration.sync.sync_all_instances",
    ],
    "daily": [
        # Phriend: rating questions for reports that went live (#2014)
        "phamos.phriend.feedback.create_due_requests",
        # Implementation Release: capacity shrinks every day, leave changes (#1986)
        "phamos.phamos.doctype.implementation_release.implementation_release.refresh_all_release_checks",
        "phamos.api.send_daily_timesheet_comment_summary",
        "phamos.phamos.doctype.team.team.update_all_teams_weekly_holidays",
        # Team Cockpit: successes found by the daily rules (#1981)
        "phamos.cockpits.team_successes.run_all_teams",
        # MIS: running month every day (starts empty); previous month on the 1st as fallback
        "phamos.phamos.doctype.monthly_implementation_summary.create_monthly_implementation_summaries.create_monthly_implementation_summaries",
        "phamos.api.send_daily_birthday_wishes",
        # MIS: auto-close open summaries once every linked SO/DN is fully delivered and billed
        "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.auto_close_fulfilled_mis",
        # Personal Cockpit: settle yesterday in running ToDo challenges (#1557)
        "phamos.api.personal_challenges.evaluate_all_challenges",
        # Event tickets: payment status for payments booked without hooks
        "phamos.marketing.billing.sync_payment_status",
        # Employment Contract: Upcoming -> Active -> Expired as dates pass (#1596)
        "phamos.phamos.doctype.employment_contract.employment_contract.update_contract_statuses",
        # Activity Cost follows contracts that start or end, while the switch is on (#2411)
        "phamos.phamos.activity_cost.daily_sync",
        # Issue Assistant: runs nobody corrected become Accepted (#2225)
        "phamos.ai_agents.agents.issue_feedback.mark_accepted_daily",
        # Shared calendar (#2480): busy times follow who joined and left; old requests are deleted
        "phamos.api.calendar_access.update_busy_times",
        # The calendars of teams and departments follow their members (#2482)
        "phamos.api.calendar_access.update_member_shares",
        "phamos.api.calendar_access.delete_old_requests",
        # Estimates (#2571): the next past project for the company, while the switch is on
        "phamos.configurator.estimate_rounds.daily",
    ],
    "weekly": [
        # Personal Cockpit: checklists left behind by ToDos deleted without hooks (#1554)
        "phamos.cockpits.maintenance.cleanup_orphan_todo_checklists",
        # Implementation Doctype library: doctypes of every module from its repository (#2267)
        "phamos.implementation.doctype_fetch.fetch_all",
    ],
    "monthly": [
        "phamos.api.send_monthly_comment_summary"
    ],
    "cron": {
        # Ophice (#2439): just after midnight, planned areas and spaces turn up and ended ones leave
        # every open map, without a reload.
        "1 0 * * *": [
            "phamos.api.ophice_history.publish_day",
            # Fog of war (#2487): the spaces that start today turn up in fog. A job of its own, so an
            # error in it never keeps the maps from their update.
            "phamos.api.ophice_fog.cover_starting_today",
        ],
        # Configurator follow-ups (#1787): send what is due, remind, pause. Working days at 08:00, never at night.
        "0 8 * * 1-5": [
            "phamos.configurator.followups.engine.send_due_followups",
        ],
        # Weekly customer report — every Monday at 07:00 server time.
        "0 7 * * 1": [
            "phamos.gitlab_integration.generate_weekly_report.send_weekly_reports_for_all_implementations",
        ],
        # GitLab: issues changed since the last sync, every 2 hours; webhooks cover the rest.
        "30 */2 * * *": [
            "phamos.gitlab_integration.gitlab_utils.sync_gitlab_data_incremental_background",
        ],
        # GitLab: full sync at night (deleted issues, parents, milestones, releases, merge requests).
        "0 2 * * *": [
            "phamos.gitlab_integration.gitlab_utils.sync_gitlab_data_background",
        ],
        # Team Cockpit: morning summary of what needs attention, weekdays (#2235).
        "30 7 * * 1-5": [
            "phamos.cockpits.team_attention.post_all_summaries",
        ],
        # Personal Cockpit: end focus sessions that ran past their limit (#1556).
        "*/5 * * * *": [
            "phamos.api.personal_focus.expire_focus_sessions",
        ],
        # Ophice: keep (or burn) encounter chats whose countdown ran out, also for closed tabs (#2057).
        "* * * * *": [
            "phamos.api.ophice.burn_due_encounters",
        ],
        # Personal Cockpit: fix today's day plans that were never started (#1559).
        "0 10 * * *": [
            "phamos.api.personal_day_plan.freeze_day_plans",
        ],
    },
}


# Testing
# -------

before_tests = "phamos.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
#	"frappe.desk.doctype.event.event.get_events": "phamos.event.get_events"
# }

override_whitelisted_methods = {
	# ERPNext's version reads Activity Cost without a permission check; the costing rate comes from
	# salary, so users who may not read Activity Cost get 0 (#2411)
	"erpnext.projects.doctype.timesheet.timesheet.get_activity_cost": "phamos.phamos.activity_cost.get_activity_cost",
	# The Desk calendar of Event also shows the chosen start of a weekly repeat (#1992)
	"frappe.desk.doctype.event.event.get_events": "phamos.events.event_calendar.get_events",
	# Confirmation links sent before Frappe 16, which no longer has this method
	"frappe.email.doctype.newsletter.newsletter.confirm_subscription": "phamos.marketing.subscription.confirm_subscription",
	# The box "Get Updates" in the footer still calls this name, also in the Newsletter app (#2601)
	"frappe.email.doctype.newsletter.newsletter.subscribe": "phamos.marketing.subscription.subscribe",
}
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
#	"Task": "phamos.task.get_dashboard_data"
# }

override_doctype_dashboards = {
    "Project": "phamos.custom_scripts.custom_python.project_dashboard.get_project_dashboard_data",
    "Delivery Note": "phamos.custom_scripts.custom_python.delivery_note_dashboard.get_delivery_note_dashboard_data",
    "Employee": "phamos.custom_scripts.custom_python.employee_dashboard.get_employee_dashboard_data",
    "Issue": "phamos.custom_scripts.custom_python.issue_dashboard.get_issue_dashboard_data",
    "Opportunity": "phamos.custom_scripts.custom_python.opportunity_dashboard.get_opportunity_dashboard_data",
    "Lead": "phamos.custom_scripts.custom_python.lead_dashboard.get_lead_dashboard_data",
    "Supplier": "phamos.custom_scripts.custom_python.supplier_dashboard.get_supplier_dashboard_data",
}

# exempt linked doctypes from being automatically cancelled
# Worked hours stay when the Delivery Note, Sales Invoice or Salary Slip that used them is cancelled: each of them
# unlinks its Timesheets itself. Without this, Desk's "Cancel All Documents" cancels the Timesheets first.
auto_cancel_exempted_doctypes = ["Timesheet"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["phamos.utils.before_request"]
# after_request = ["phamos.utils.after_request"]

# Job Events
# ----------
# before_job = ["phamos.utils.before_job"]
# after_job = ["phamos.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
#	{
#		"doctype": "{doctype_1}",
#		"filter_by": "{filter_by}",
#		"redact_fields": ["{field_1}", "{field_2}"],
#		"partial": 1,
#	},
#	{
#		"doctype": "{doctype_2}",
#		"filter_by": "{filter_by}",
#		"partial": 1,
#	},
#	{
#		"doctype": "{doctype_3}",
#		"strict": False,
#	},
#	{
#		"doctype": "{doctype_4}"
#	}
# ]

# Personal Cockpit focus sessions belong to their user: exported and deleted with the user's data.
user_data_fields = [
	{"doctype": "Focus Session", "filter_by": "user", "redact_fields": ["break_out_reason"]},
	{"doctype": "ToDo Challenge", "filter_by": "user", "redact_fields": ["title"]},
	{"doctype": "Day Plan", "filter_by": "user", "redact_fields": ["reflection"]},
	{
		"doctype": "Idea",
		"filter_by": "user",
		"redact_fields": ["title", "content", "summary", "snapshot_title", "snapshot_content"],
	},
	{"doctype": "Idea Writing Session", "filter_by": "user"},
	{"doctype": "Idea Vote", "filter_by": "user"},
	# Requests for more room on the Ophice map (#2438)
	{"doctype": "Ophice Space Request", "filter_by": "requested_by", "redact_fields": ["reason", "decision_reason"]},
	# Who asked whom for their calendar, and what was shared with them (#2480)
	{"doctype": "Calendar Access Request", "filter_by": "requested_by", "redact_fields": ["reason"]},
	{"doctype": "Calendar Access Request", "filter_by": "calendar", "redact_fields": ["reason"]},
	{"doctype": "Mailcow DAV Share", "filter_by": "shared_with"},
	# Phriend's rating questions and answers (#2014)
	{"doctype": "Phriend Feedback", "filter_by": "user", "redact_fields": ["comment"]},
	# Configurator follow-ups and their answers, by the prospect's address (#1787)
	{"doctype": "Configurator Follow-up", "filter_by": "contact_email"},
	# Who estimated how many hours for a configuration (#2570)
	{"doctype": "Estimate", "filter_by": "user"},
	# Event attendees are matched by their email address (they have no user account).
	{"doctype": "Attendee", "filter_by": "email", "redact_fields": ["first_name", "last_name", "full_name",
		"phone", "company_name", "job_title", "notes", "follow_up_notes"]},
]

# Automatically update python controller files with type annotations for this app.
export_python_type_annotations = True

# Authentication and authorization
# --------------------------------

# auth_hooks = [
#	"phamos.auth.validate"
# ]

# Days until old rows are deleted; added to Log Settings by its daily clean-up, where it can be changed.
# The step log (#2543) stays off until the privacy owner has set its period (#2547); 90 is a placeholder.
default_log_clearing_doctypes = {"Configurator Step": 90}

# A reaction taken back in Raven or on the map goes live to the chats on the map (#2476).
raven_message_reaction_after_delete = ["phamos.api.ophice_channel.on_reaction_delete"]
