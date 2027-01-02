from frappe import _
import frappe
from frappe.core.doctype.communication.email import _make as make_communication
from email.utils import formataddr
from frappe.rate_limiter import rate_limit
from datetime import datetime, timedelta
from icalendar import Calendar, Event, Alarm
import pytz
import hashlib

no_cache = 1


def get_context(context):
	applicant_id = frappe.form_dict.get("name")

	if not frappe.db.exists("Job Applicant", applicant_id):
		return {"status": "error", "message": "Job Applicant not found"}

	context.job_applicant = frappe.db.get_value("Job Applicant", applicant_id, ["applicant_name", "job_title", "custom_interview_slot_booked"], as_dict=1)
	if context.job_applicant.get("job_title"):
		context.job_applicant["job_title"] = frappe.db.get_value("Job Opening", context.job_applicant.get("job_title"), "job_title")
	return context


def _new_interview(applicant, interview_round):
	"""HRMS's own create_interview needs a logged-in user from version 16 on; this page is public.
	The caller adds the interviewers."""
	# HRMS 16 has Interview Type instead of Interview Round
	fieldname = "interview_round" if frappe.get_meta("Interview").has_field("interview_round") else "interview_type"
	doctype = "Interview Round" if fieldname == "interview_round" else "Interview Type"
	designation = frappe.db.get_value(doctype, interview_round, "designation")
	if designation and applicant.designation and designation != applicant.designation:
		frappe.throw(_("{0} is only for the Designation {1}").format(interview_round, designation))
	return frappe.get_doc({
		"doctype": "Interview",
		fieldname: interview_round,
		"job_applicant": applicant.name,
		"designation": applicant.designation,
		"resume_link": applicant.resume_link,
		"job_opening": applicant.job_title,
	})


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=1, seconds=60)
def schedule_interview(applicant_id, interview_date, interview_slot):
	try:
		if not frappe.db.exists("Job Applicant", applicant_id):
			return {"status": "error", "message": "Job Applicant not found"}

		applicant_doc = frappe.get_doc("Job Applicant", applicant_id)
		
		settings = frappe.get_single("Recruitment Settings")
		config = settings.get_interview_config(applicant_doc.job_title)
		
		interview_round = config["interview_round"]
		interviewers = config["interviewers"]
		
		start_time_str, end_time_str = interview_slot.split(" - ")
		from_time = datetime.strptime(start_time_str, "%H:%M").time()
		to_time = datetime.strptime(end_time_str, "%H:%M").time()
		interview = _new_interview(applicant_doc, interview_round)
		interview.scheduled_on = interview_date
		interview.from_time = from_time
		interview.to_time = to_time

		cc = []
		for d in interviewers:
			interview.append("interview_details", {
				"interviewer": d.user,
			})
			cc.append(d.user)

		interview.save(ignore_permissions=True)

		applicant_doc.custom_interview_slot_booked = 1
		applicant_doc.save(ignore_permissions=True)
		recipients = [applicant_doc.email_id]
		send_interview_schedule_email(applicant_doc, interview.scheduled_on, interview_slot, recipients, cc=cc)
		return {"status": "success"}

	except Exception as e:
		frappe.db.rollback()
		frappe.log_error(f"Interview Scheduling Error: {str(e)} \n {frappe.get_traceback()}", "Schedule Interview")
		return {"status": "error", "message": "Contact Administrator"}


@frappe.whitelist(allow_guest=True)
def get_available_slots(applicant_id):
	slots_dict = {}

	interview_slots = frappe.get_all(
		"Interview Booking Slots",
		filters={"parent": applicant_id, "parenttype": "Job Applicant", "parentfield": "custom_available_slots"},
		fields=["date", "from_time", "to_time"],
		order_by="date asc, from_time asc"
	)

	for slot in interview_slots:
		date_str = slot.get("date").strftime("%Y-%m-%d")
		time_slot = f"{slot.get('from_time')} - {slot.get('to_time')}" 

		if date_str in slots_dict:
			slots_dict[date_str].append(time_slot)
		else:
			slots_dict[date_str] = [time_slot]

	formatted_slots = [{date: times} for date, times in slots_dict.items()]
	
	return formatted_slots


def send_interview_schedule_email(applicant_doc, interview_date, interview_slot, recipients, cc=[]):
	# Get interview configuration from Recruitment Settings
	# This will throw ValidationError if config is not found
	settings = frappe.get_single("Recruitment Settings")
	config = settings.get_interview_config(applicant_doc.job_title)
	
	if applicant_doc.job_title:
		job_title = frappe.db.get_value("Job Opening", applicant_doc.job_title, "job_title")
		job_title = "<b>{0}</b> position".format(job_title)
	else:
		job_title = "job"

	sender = None
	if config.get("sender") and config.get("sender_email"):
		sender = formataddr((config["sender"], config["sender_email"]))
	else:
		raise Exception(_("Sender Email is not configured in Recruitment Settings"))
	
	if not config.get("interview_confirmation"):
		raise Exception(_("Interview Confirmation Email Template is not configured in Recruitment Settings"))

	email_template = frappe.get_doc("Email Template", config["interview_confirmation"])
	subject = email_template.subject

	key = f"For-{applicant_doc.job_title}-Candidate-{applicant_doc.applicant_name}"
	hashed_value = hashlib.sha256(key.encode()).hexdigest()
	short_hash = str(int(hashed_value, 16))[:7] 
	interview_link = f"https://meet.jit.si/JobInterviewPhamos-{short_hash}"
	ics_filename, ics_data = create_interview_ics(applicant_doc, interview_date, interview_slot, interview_link, cc=cc)
	attachments = [{"fname": ics_filename, "fcontent": ics_data}]

	message = frappe.render_template(email_template.response_html, {
		"applicant_name": applicant_doc.get("applicant_name", "Candidate"),
		"job_title": job_title,
		"interview_date": interview_date,
		"interview_slot": interview_slot,
		"interview_link": interview_link
	})

	communication = make_communication(
		doctype=applicant_doc.doctype,
		name=applicant_doc.name,
		content=message,
		subject=subject,
		sender=sender,
		recipients=recipients,
		communication_medium="Email",
		send_email=False,
		attachments=attachments,
		cc=cc,
		communication_type="Automated Message",
	).get("name")

	frappe.sendmail(
		recipients=recipients,
		subject=subject,
		sender=sender,
		cc=cc,
		message=message,
		reference_doctype=applicant_doc.doctype,
		reference_name=applicant_doc.name,
		attachments=attachments,
		expose_recipients="header",
		communication=communication,
	)


def create_interview_ics(applicant_doc, interview_date, interview_slot, meeting_link, timezone_str="Europe/Berlin", cc=[]):
	start_time_str, end_time_str = interview_slot.split(" - ")
	timezone = pytz.timezone(timezone_str)

	start_naive = datetime.strptime(f"{interview_date} {start_time_str}", "%Y-%m-%d %H:%M")
	end_naive = datetime.strptime(f"{interview_date} {end_time_str}", "%Y-%m-%d %H:%M")

	start_local = timezone.localize(start_naive)
	end_local = timezone.localize(end_naive)

	cal = Calendar()
	cal.add('prodid', '-//Interview Scheduler//phamos.eu//')
	cal.add('version', '2.0')

	event = Event()
	event.add('summary', f"Interview: {applicant_doc.applicant_name}")
	event.add('dtstart', start_local)
	event.add('dtend', end_local)
	event.add('description', f"Interview for {applicant_doc.applicant_name}\nMeeting Link: {meeting_link}")
	event.add('location', meeting_link if meeting_link else "Office")
	event.add('uid', f"{applicant_doc.applicant_name}-{interview_date}")

	alarm = Alarm()
	alarm.add('action', 'DISPLAY')
	alarm.add('description', "Reminder: Interview in 30 minutes.")
	alarm.add('trigger', timedelta(minutes=-30))
	event.add_component(alarm)

	attendee = f"mailto:{applicant_doc.email_id}"
	event.add('attendee', attendee)
	for interviewer in cc:
		interviewer_email = f"mailto:{interviewer}"
		event.add('attendee', interviewer_email)

	cal.add_component(event)

	ics_filename = "interview.ics"

	ics_content = cal.to_ical().decode('utf-8')

	return ics_filename, ics_content
