# Copyright (c) 2025, phamos.eu and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class GitLabSettings(Document):
	pass


@frappe.whitelist()
def count_gitlab_projects():
	"""For the question before "Set Webhooks". Who may set them may not be allowed to read GitLab
	Projects, so the page can't count them itself."""
	frappe.has_permission("GitLab Settings", "write", throw=True)
	return frappe.db.count("GitLab Project")
