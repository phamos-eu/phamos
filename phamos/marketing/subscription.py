# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Double opt-in for an Email Group: a signed link by email, the address joins after the click.

Frappe 15 has this in its Newsletter doctype. Frappe 16 no longer has that doctype, so the two steps
live here and work the same on both versions. Links that were sent before the update point at
Frappe's own method; `override_whitelisted_methods` in hooks.py brings them here.
"""

import frappe
from frappe import _
from frappe.email.doctype.email_group.email_group import add_subscribers
from frappe.rate_limiter import rate_limit
from frappe.utils import get_url, validate_email_address
from frappe.utils.verified_command import get_signed_params, verify_request

CONFIRM_METHOD = "phamos.marketing.subscription.confirm_subscription"


def _website_group():
	"""Email Group of the box "Get Updates" in the footer. Same name as in Frappe 15, in the site's language."""
	return _("Website", lang=frappe.db.get_default("language"))


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60 * 60)
def subscribe(email):
	"""The box "Get Updates" in the footer. Its script calls a method that Frappe 16 no longer has (#2601)."""
	send_confirmation(validate_email_address(email, throw=True), _website_group())


def send_confirmation(email, email_group):
	"""Send the confirmation link. Nothing is stored before the link is opened."""
	params = get_signed_params({"email": email, "email_group": email_group})
	confirmation_url = f"{get_url('/api/method/' + CONFIRM_METHOD)}?{params}"

	template = frappe.db.get_value("Email Group", email_group, "confirmation_email_template")
	if template:
		template = frappe.get_doc("Email Template", template)
		subject = template.subject
		content = frappe.render_template(
			template.response,
			{"email": email, "confirmation_url": confirmation_url, "email_group": email_group},
		)
	else:
		subject = _("Confirm Your Email")
		content = """
			<p>{}. {}.</p>
			<p><a href="{}">{}</a></p>
		""".format(
			_("Thank you for your interest in subscribing to our updates"),
			_("Please verify your Email Address"),
			confirmation_url,
			_("Click here to verify"),
		)

	frappe.sendmail(email, subject=subject, content=content)


@frappe.whitelist(allow_guest=True)
def confirm_subscription(email, email_group=None):
	"""The link in the email. Only a link signed by this site gets past the first check."""
	if not verify_request():
		return

	if email_group == _website_group() and not frappe.db.exists("Email Group", email_group):
		frappe.get_doc({"doctype": "Email Group", "title": email_group}).insert(ignore_permissions=True)

	if not email_group or not frappe.db.exists("Email Group", email_group):
		frappe.respond_as_web_page(
			_("Not available"), _("This mailing list no longer exists."), indicator_color="orange"
		)
		return

	# The visitor is a guest: the signature is what allows the change.
	frappe.flags.ignore_permissions = True
	add_subscribers(email_group, email)
	frappe.db.commit()  # the link is opened with GET, which Frappe does not commit by itself

	welcome_url = frappe.get_doc("Email Group", email_group).get_welcome_url(email)
	if welcome_url:
		frappe.local.response["type"] = "redirect"
		frappe.local.response["location"] = welcome_url
	else:
		frappe.respond_as_web_page(
			_("Confirmed"),
			_("{0} has been successfully added to the Email Group.").format(frappe.utils.escape_html(email)),
			indicator_color="green",
		)
