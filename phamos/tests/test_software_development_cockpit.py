# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The Software Development cockpit (#1462) is wired like the other department cockpits."""

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import human_resources_spa
from phamos.api import software_development_spa as sd
from phamos.api.issue_chat import COCKPIT_PATHS


def _whitelisted(module):
	return {name for name, fn in vars(module).items() if callable(fn) and fn in frappe.whitelisted}


class TestSoftwareDevelopmentCockpit(FrappeTestCase):
	def test_config_fields_exist_in_cockpit_settings(self):
		meta = frappe.get_meta("Cockpit Settings")
		self.assertTrue(meta.has_field(sd.CONFIG.department_field))
		self.assertTrue(meta.has_field(sd.CONFIG.project_field))

	def test_settings_keys_match_frontend_config(self):
		# software_development_frontend/src/config.js reads these keys from get_software_development_settings.
		self.assertEqual(sd.CONFIG.project_name_key, "software_development_timesheet_project_name")
		self.assertEqual(sd.CONFIG.project_count_key, "software_development_project_count")

	def test_exposes_the_same_endpoints_as_human_resources(self):
		# The shared spa_shared views call these by name, so a missing one breaks a screen.
		expected = {
			name.replace("get_human_resources_settings", sd.CONFIG.settings_method_name)
			for name in _whitelisted(human_resources_spa)
		} - {"get_privacy_settings"}  # only the Human Resources Cockpit hides values (#1839)
		self.assertEqual(_whitelisted(sd), expected)

	def test_software_development_issues_open_in_its_cockpit(self):
		# Raven's Issue links (issue_chat.document_link) route by this table.
		self.assertIn(
			("software_development_department", "/software-development-cockpit"),
			COCKPIT_PATHS,
		)
