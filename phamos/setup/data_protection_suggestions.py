# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""What phamos suggests for its own data protection register (#2539).

This is data of our sites, not part of the Data Protection module: the module reads it through the hook
``data_protection_suggestions`` and moves into its own app without it.

A draft from the code. It names doctypes, fields and systems, never records and never a credential. It counts
only after a person has checked it. On purpose it holds no legal basis, no period and nobody responsible: the
module would not read them either. Where the code cannot tell, the text says "To check".

The systems are the ones named in the incident milestone (Frappe Cloud security incident 2026-12-23), by name only.
"""

TO_CHECK = "To check: who runs it and where it is."

SYSTEMS = [
	{
		"system_name": "ERPNext on Frappe Cloud",
		"operator": "Frappe (Frappe Cloud)",
		"location_details": "To check: the region our sites run in.",
		"purpose": "Runs our ERPNext, production and develop site: the database, the files and the backups.",
	},
	{
		"system_name": "GitLab",
		"location_details": TO_CHECK,
		"purpose": "Code, issues and merge requests for our own work and for customers.",
	},
	{
		"system_name": "Mailcow",
		"location_details": TO_CHECK,
		"purpose": "Mailboxes, calendars and address books of the team.",
	},
	{
		"system_name": "Bank",
		"location_details": "To check: which bank, and whether the bank access (Kefiya) is set up.",
		"purpose": "Payments to and from customers, suppliers and employees. A receiver, not a system of ours.",
	},
	{
		"system_name": "Tax advisor",
		"location_details": "To check: whether bookkeeping and payroll go to a tax advisor, and to whom.",
		"purpose": "Bookkeeping, payroll and the yearly accounts. A receiver, not a system of ours.",
	},
	{
		"system_name": "Mistral",
		"operator": "Mistral AI",
		"location_details": "To check: where the service runs.",
		"purpose": "AI service. Texts from ERPNext are sent to it when an AI function is used. To check: which functions are switched on.",
	},
	{
		"system_name": "BookStack",
		"location_details": TO_CHECK,
		"purpose": "Guides for customers and the team. People get an account there.",
	},
	{
		"system_name": "Mattermost",
		"location_details": TO_CHECK,
		"purpose": "Team chat outside ERPNext. To check: whether it is still in use.",
	},
	{
		"system_name": "NextChapter",
		"location_details": TO_CHECK,
		"purpose": "Ideas are imported from it into ERPNext. To check: whether they name people.",
	},
]

HOSTING = {"system": "ERPNext on Frappe Cloud", "what_it_gets": "The records, the files and the backups."}
MAIL = "Mailcow"


def _row(document_type, fields, note=None):
	return {"document_type": document_type, "fields": fields, "note": note}


def _to(system, what_it_gets):
	return {"system": system, "what_it_gets": what_it_gets}


def _files(note):
	"""The files of an activity. Files are a place, not a purpose, so each activity that takes them names them."""
	return _row("File", ["file_name", "file_url", "attached_to_doctype", "attached_to_name"], note)


PROCESSING_ACTIVITIES = [
	{
		"activity_name": "Answering configurator requests",
		"purpose": "Answer a configuration that was sent to us, prepare an offer and ask the follow-up questions the prospect agreed to.",
		"data_subjects": "People who fill in the ERPNext configurator: prospects and their contact persons.",
		"doctypes": [
			_row(
				"Implementation Configuration",
				[
					"contact_name",
					"contact_email",
					"company_name",
					"answers",
					"modules.comments",
					"reference_consent",
					"reference_consent_on",
					"sales_contact",
					"lead",
				],
				'The answers are free text and can name people. Once files can be uploaded: tick "Takes Files from Outside".',
			),
			_row(
				"Implementation Configuration Revision",
				["made_by", "note", "snapshot"],
				"Each revision is a full copy of the answers.",
			),
			_row(
				"Configurator Follow-up",
				["contact_email", "answers.value", "answers.value_text", "ai_tool"],
				"To check: which AI tools get the answers when a follow-up is written with one.",
			),
			_row(
				"Configurator Step",
				["session_code", "staff", "language", "day"],
				"The log of steps in the configurator. To check: whether a session code leads back to a person.",
			),
			_row(
				"Lead",
				[
					"salutation",
					"first_name",
					"last_name",
					"lead_name",
					"job_title",
					"email_id",
					"mobile_no",
					"phone",
					"company_name",
					"phamos_contact_consent",
					"phamos_contact_consent_on",
				],
				'The consent to follow-up questions is recorded here. Lead is also in "Winning new customers".',
			),
		],
		"systems": [HOSTING, _to("Mistral", "To check: whether answers are sent to it.")],
	},
	{
		"activity_name": "Winning new customers",
		"purpose": "Win new customers: know who asked for what, and stay in touch.",
		"data_subjects": "Leads and contact persons at companies that are not customers yet.",
		"doctypes": [
			_row(
				"Lead",
				[
					"salutation",
					"first_name",
					"middle_name",
					"last_name",
					"lead_name",
					"job_title",
					"gender",
					"email_id",
					"mobile_no",
					"whatsapp_no",
					"phone",
					"website",
					"company_name",
					"city",
					"country",
					"custom_status_comment",
					"notes.note",
				],
			),
			_row(
				"Opportunity",
				[
					"party_name",
					"customer_name",
					"contact_person",
					"contact_display",
					"contact_email",
					"contact_mobile",
					"job_title",
					"notes.note",
				],
			),
			_row(
				"Prospect",
				[
					"company_name",
					"prospect_owner",
					"website",
					"leads.lead_name",
					"leads.email",
					"leads.mobile_no",
				],
			),
			_row(
				"Lead Data",
				[
					"salutation",
					"first_name",
					"middle_name",
					"last_name",
					"job_title",
					"email",
					"card_email",
					"mobile_no",
					"phone",
					"organization_name",
					"city",
					"country",
					"lead_data",
				],
				"Imported lead data, business cards included. To check: where the data comes from and whether the people know.",
			),
		],
		"systems": [HOSTING, _to(MAIL, "The emails we exchange with leads.")],
	},
	{
		"activity_name": "Working with customers",
		"purpose": "Deliver our services and stay in contact with the people we work with at the customer.",
		"data_subjects": "Contact persons at customers.",
		"doctypes": [
			_row(
				"Customer",
				[
					"customer_name",
					"customer_primary_contact",
					"mobile_no",
					"email_id",
					"primary_address",
					"tax_id",
					"website",
				],
			),
			_row(
				"Contact",
				[
					"salutation",
					"first_name",
					"middle_name",
					"last_name",
					"full_name",
					"designation",
					"department",
					"gender",
					"email_id",
					"phone",
					"mobile_no",
					"image",
					"email_ids.email_id",
					"phone_nos.phone",
				],
				"Contact is also used for leads and suppliers.",
			),
			_row(
				"Address",
				[
					"address_title",
					"address_line1",
					"address_line2",
					"city",
					"state",
					"country",
					"pincode",
					"email_id",
					"phone",
				],
			),
		],
		"systems": [
			HOSTING,
			_to(MAIL, "The emails we exchange with contact persons, and address book entries."),
			_to("GitLab", "To check: names of contact persons in issues."),
		],
	},
	{
		"activity_name": "Customer support",
		"files_from_outside": 1,
		"purpose": "Solve problems that customers report in their systems.",
		"data_subjects": "The people who report a problem, and the people whose data shows in screenshots and examples from the customer's system.",
		"doctypes": [
			_row(
				"Issue",
				[
					"raised_by",
					"subject",
					"description",
					"customer",
					"contact",
					"phriend_reported_by",
					"phriend_reported_by_name",
					"phriend_comment",
					"phriend_screenshot",
					"phriend_page_url",
				],
				'Screenshots can show data from the customer\'s system. Open question for the data protection officer: do we act for the customer there? Then tick "Processed for a Customer".',
			),
			_files("Screenshots and files attached to a ticket."),
		],
		"systems": [
			HOSTING,
			_to(MAIL, "Tickets that arrive by email."),
			_to("GitLab", "To check: problem descriptions and screenshots copied into issues."),
			_to("Mistral", "To check: ticket texts, when an AI function helps to answer."),
		],
	},
	{
		"activity_name": "Personnel administration",
		"special_categories": 1,
		"purpose": "Employ people: contracts, working time, leave and expenses.",
		"data_subjects": "Employees, former employees and the people they name for emergencies.",
		"doctypes": [
			_row(
				"Employee",
				[
					"salutation",
					"first_name",
					"middle_name",
					"last_name",
					"employee_name",
					"gender",
					"date_of_birth",
					"image",
					"cell_number",
					"personal_email",
					"company_email",
					"current_address",
					"permanent_address",
					"person_to_be_contacted",
					"emergency_phone_number",
					"relation",
					"bank_name",
					"bank_ac_no",
					"iban",
					"marital_status",
					"blood_group",
					"health_details",
					"passport_number",
					"user_id",
				],
				"Blood group and health details are special categories of data. To check: whether we fill them.",
			),
			_row(
				"Attendance",
				["employee_name", "attendance_date", "status", "leave_type", "in_time", "out_time"],
			),
			_row(
				"Leave Application",
				["employee_name", "leave_type", "from_date", "to_date", "description"],
				"Sick leave is health data.",
			),
			_row(
				"Employee Checkin",
				["employee", "employee_name", "time", "device_id", "latitude", "longitude"],
			),
			_row(
				"Timesheet",
				["employee_name", "user", "note", "time_logs.description"],
				"The hours are history for statistics and invoices. To check: whether the person can be removed later.",
			),
			_row("Expense Claim", ["employee", "employee_name", "expense_approver", "remark"]),
			_row(
				"Person Web Profile",
				[
					"full_name",
					"designation",
					"image",
					"email_id",
					"legacy_email",
					"legacy_bio",
					"publication_consent",
					"publication_consent_date",
					"alumni_consent",
					"alumni_consent_date",
					"contact_consent",
					"contact_consent_date",
				],
				"Shown on the public website. The consents are recorded here.",
			),
		],
		"systems": [
			HOSTING,
			_to(MAIL, "Mailboxes, calendars and address books."),
			_to("GitLab", "Names, and the work of developers."),
			_to("BookStack", "Accounts of the team."),
		],
	},
	{
		"activity_name": "Payroll",
		"purpose": "Pay salaries and keep the payroll records.",
		"data_subjects": "Employees and former employees.",
		"doctypes": [
			_row(
				"Salary Slip",
				[
					"employee",
					"employee_name",
					"bank_name",
					"bank_account_no",
					"gross_pay",
					"net_pay",
					"total_deduction",
					"earnings.amount",
					"deductions.amount",
				],
				"To check: pay slips can show church tax and sick pay, which are special categories of data.",
			),
			_row("Salary Structure Assignment", ["employee", "employee_name", "base", "variable"]),
			_row("Additional Salary", ["employee", "employee_name", "salary_component", "amount"]),
			_row("Payroll Entry", ["employees.employee", "employees.employee_name"]),
		],
		"systems": [
			HOSTING,
			_to("Tax advisor", "To check: what payroll needs."),
			_to("Bank", "Names and bank details in salary payments."),
		],
	},
	{
		"activity_name": "Application procedure",
		"files_from_outside": 1,
		"purpose": "Fill open positions: read applications, hold interviews, make offers.",
		"data_subjects": "People who apply for a job.",
		"doctypes": [
			_row(
				"Job Applicant",
				[
					"applicant_name",
					"email_id",
					"phone_number",
					"country",
					"custom_day_of_birth",
					"custom_gender",
					"cover_letter",
					"resume_attachment",
					"resume_link",
					"lower_range",
					"upper_range",
					"notes",
					"applicant_rating",
				],
				"The CV is a file from outside. The website form for applications needs no login.",
			),
			_row("Job Offer", ["applicant_name", "applicant_email", "offer_terms.value"]),
			_row(
				"Interview",
				["job_applicant", "resume_link", "interview_summary", "interview_details.interviewer"],
			),
			_row(
				"Interview Feedback",
				["job_applicant", "interviewer", "result", "feedback", "skill_assessment.rating"],
			),
			_files("The CV and other files of an application."),
		],
		"systems": [HOSTING, _to(MAIL, "Applications that arrive by email, with the CV.")],
	},
	{
		"activity_name": "Running events",
		"purpose": "Run our events: registration, tickets, check-in and the list of attendees.",
		"data_subjects": "People who register for an event, and the buyers of their tickets.",
		"doctypes": [
			_row(
				"Attendee",
				[
					"salutation",
					"first_name",
					"last_name",
					"full_name",
					"email",
					"phone",
					"company_name",
					"job_title",
					"privacy_consent",
					"privacy_consent_on",
					"newsletter_consent",
					"newsletter_consent_on",
					"share_with_attendees_consent",
					"share_with_attendees_consent_on",
					"checked_in_on",
					"checked_in_by",
				],
				"The consents to the privacy notice, the newsletter and the list of attendees are recorded here.",
			),
			_row(
				"Event Ticket Order",
				[
					"buyer_first_name",
					"buyer_last_name",
					"buyer_name",
					"buyer_email",
					"buyer_phone",
					"billing_name",
					"billing_company",
					"billing_vat_id",
					"billing_email",
					"billing_address_line1",
					"billing_address_line2",
					"billing_postcode",
					"billing_city",
					"billing_country",
				],
			),
		],
		"systems": [HOSTING, _to(MAIL, "Confirmations and tickets sent by email.")],
	},
	{
		"activity_name": "Answering requests about personal data",
		"purpose": "Answer people who ask for a copy of their data or want it deleted.",
		"data_subjects": "Visitors of the website and people with a login.",
		"doctypes": [
			_row("Personal Data Download Request", ["user", "user_name"]),
			_row("Personal Data Deletion Request", ["email", "status"]),
		],
		"systems": [HOSTING],
	},
	{
		"activity_name": "Internal communication",
		"files_from_outside": 1,
		"purpose": "Talk to each other at work: channels, direct messages and the chats in the cockpits and on the ophice map.",
		"data_subjects": "Everyone who writes in a chat or is named in one: the team, and guests where they are let in.",
		"doctypes": [
			_row(
				"Raven Message",
				["text", "content", "file", "link_doctype", "link_document"],
				"Free text and files. Who wrote a message is its owner, which is not a field that can be ticked here.",
			),
			_row(
				"Raven User",
				["user", "full_name", "first_name", "user_image", "availability_status", "custom_status"],
			),
			_row("Ophice Chat Batch", ["participants.user", "events.user", "events.at"]),
			_row("Ophice Encounter", ["user_a", "user_b", "opened_at", "jitsi_room"]),
			_files("Files sent in a chat."),
		],
		"systems": [HOSTING, _to("Mattermost", "To check: whether messages still live there.")],
	},
	{
		"activity_name": "Correspondence and appointments",
		"files_from_outside": 1,
		"purpose": "Write and receive emails, keep them next to the lead, customer, project or ticket they belong to, and plan appointments.",
		"data_subjects": "Everyone who writes to us or is written to, and everyone invited to an appointment.",
		"doctypes": [
			_row(
				"Communication",
				[
					"sender",
					"sender_full_name",
					"recipients",
					"cc",
					"bcc",
					"phone_no",
					"subject",
					"content",
					"text_content",
				],
				"An email belongs to the record it is linked to. To check: whether it follows that record's period.",
			),
			_row("Email Queue", ["sender", "message", "recipients.recipient"]),
			_row("Email Account", ["email_id", "email_account_name"]),
			_row("Event", ["subject", "description", "location", "sender", "event_participants.email"]),
			_row("Calendar Access Request", ["calendar", "requested_by", "decided_by", "reason"]),
			_row(
				"Mailcow DAV Password", ["user", "shares.shared_with"], "The access to a person's calendars."
			),
			_files("Files that arrive with an email. Nobody looks at them after that today."),
		],
		"systems": [
			HOSTING,
			_to(MAIL, "Every email we send and receive, with its attachments, and the calendars."),
		],
	},
	{
		"activity_name": "Access and IT security",
		"purpose": "Give people access to the system and see who did what, for security.",
		"data_subjects": "Everyone with a login: employees, and customers and partners with portal access.",
		"doctypes": [
			_row(
				"User",
				[
					"email",
					"first_name",
					"middle_name",
					"last_name",
					"full_name",
					"username",
					"gender",
					"birth_date",
					"phone",
					"mobile_no",
					"location",
					"bio",
					"user_image",
					"last_login",
					"last_ip",
					"last_active",
				],
			),
			_row(
				"Activity Log",
				["user", "full_name", "ip_address", "subject", "content"],
				"Logins and failed logins.",
			),
			_row(
				"Access Log",
				["user", "export_from", "reference_document", "report_name", "page"],
				"Who exported or printed what.",
			),
			_row(
				"Version",
				["ref_doctype", "docname", "data"],
				"Keeps the old values of changed fields, personal ones included.",
			),
			_row("Comment", ["comment_email", "comment_by", "content", "ip_address"]),
		],
		"systems": [HOSTING],
	},
	{
		"activity_name": "Newsletter",
		"purpose": "Send our newsletter to people who asked for it.",
		"data_subjects": "Readers of the newsletter.",
		"doctypes": [
			_row(
				"Email Group Member",
				["email", "unsubscribed"],
				"To check: where and when the consent was given is not recorded here.",
			),
			_row("Email Unsubscribe", ["email"]),
		],
		"systems": [HOSTING, _to(MAIL, "The email addresses, when a newsletter is sent.")],
	},
	{
		"activity_name": "Invoicing and bookkeeping",
		"purpose": "Write invoices, book payments and keep the books.",
		"data_subjects": "Contact persons named on invoices and payments of customers and suppliers.",
		"doctypes": [
			_row(
				"Sales Invoice",
				[
					"customer_name",
					"contact_person",
					"contact_display",
					"contact_mobile",
					"contact_email",
					"customer_address",
					"address_display",
					"tax_id",
				],
			),
			_row(
				"Purchase Invoice",
				[
					"supplier_name",
					"contact_person",
					"contact_display",
					"contact_mobile",
					"contact_email",
					"supplier_address",
					"address_display",
					"tax_id",
				],
			),
			_row(
				"Payment Entry",
				["party_name", "contact_person", "contact_email", "party_bank_account", "remarks"],
			),
		],
		"systems": [
			HOSTING,
			_to("Tax advisor", "To check: the bookings, with the names on invoices."),
			_to("Bank", "Names and bank details in payments."),
		],
	},
]


def suggestions():
	"""For the hook ``data_protection_suggestions``."""
	return {"systems": SYSTEMS, "processing_activities": PROCESSING_ACTIVITIES}
