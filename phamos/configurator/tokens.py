# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Signed links to an Implementation Configuration (#2245), e.g. the summary page sent by email.

Built on the HMAC with expiry of the event consent links (phamos.marketing.ticketing). The purpose
is part of the signed reference, so a token for one purpose never works for another, nor for
another configuration.
"""

from frappe.utils import add_to_date, now_datetime

from phamos.marketing.ticketing import consent_token, verify_consent_token


PURPOSES = {"summary", "followup"}


def make_token(configuration, purpose, days):
	"""A token for `purpose` on `configuration`, valid for `days` days."""
	if days <= 0:
		raise ValueError("days must be positive")
	exp = int(add_to_date(now_datetime(), days=days).timestamp())
	return consent_token(_reference(configuration, purpose), exp)


def verify_token(configuration, purpose, token):
	"""Whether `token` was made for this configuration and purpose and has not expired."""
	if purpose not in PURPOSES or not configuration:
		return False
	return verify_consent_token(_reference(configuration, purpose), token)


def _reference(configuration, purpose):
	if purpose not in PURPOSES:
		raise ValueError(f"unknown token purpose {purpose!r}")
	return f"implementation-configuration|{purpose}|{configuration}"
