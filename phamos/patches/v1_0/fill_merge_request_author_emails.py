"""Stored GitLab merge requests without an author address get it from the author's user name (#2511).

GitLab shows addresses only to an administrator's token. Merge requests synced without one were
stored without `author_email`, and the sync only fetches what changed since its last run: one that
is merged and never touched again would stay empty, and the Team Cockpit would never count it.

Same rule as the sync: the one ERPNext User called like the GitLab user. Several or none: the field
stays empty. An address that is there stays. No GitLab calls. Issues need no patch: the full sync at
night fetches all of them.
"""

import frappe

from phamos.gitlab_integration.gitlab_utils import _email_of_erpnext_user

DOCTYPE = "GitLab Merge Request"


def execute():
	if not frappe.db.table_exists(DOCTYPE):
		return
	if not {"author_email", "author_username"} <= set(frappe.db.get_table_columns(DOCTYPE)):
		return

	emails = {}
	for row in frappe.get_all(
		DOCTYPE,
		filters={"author_email": ["is", "not set"], "author_username": ["is", "set"]},
		fields=["name", "author_username"],
	):
		username = row.author_username.strip().lower()
		if username not in emails:
			emails[username] = _email_of_erpnext_user(username)
		if emails[username]:
			frappe.db.set_value(DOCTYPE, row.name, "author_email", emails[username], update_modified=False)
