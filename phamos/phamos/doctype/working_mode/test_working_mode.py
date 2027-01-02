# Copyright (c) 2026, Phamos GmbH and Contributors
# See license.txt

"""Working Mode (phamos/phamos#2408): the patch that creates the four modes, and get_working_modes."""

from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.patches.v1_0 import create_working_modes
from phamos.phamos.doctype.working_mode.working_mode import DEFAULT_WORKING_MODES, get_working_modes

WORKING_MODE = "Working Alone"


def ensure_working_mode(name=WORKING_MODE):
	"""The Working Mode the timesheet tests book on; the patch creates it on every migrated site."""
	if not frappe.db.exists("Working Mode", name):
		frappe.get_doc({"doctype": "Working Mode", "working_mode": name}).insert(ignore_permissions=True)
	return name


class TestWorkingMode(FrappeTestCase):
	def setUp(self):
		patcher = patch("frappe.db.commit")
		patcher.start()
		self.addCleanup(patcher.stop)
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_patch_creates_the_four_modes_and_runs_again_safely(self):
		names = [name for name, _sort, _description in DEFAULT_WORKING_MODES]
		self.assertEqual(
			names,
			["Working Alone", "Working in the Team", "Working with Customer", "Working with other External Party"],
		)
		frappe.db.set_value("Working Mode", ensure_working_mode(), {"disabled": 1, "sort_order": 99})
		# A mode that is missing is created; the standard ones are not deleted for this.
		missing = ("WM Test Mode", 50, "Only in this test.")
		with patch.object(create_working_modes, "DEFAULT_WORKING_MODES", DEFAULT_WORKING_MODES + (missing,)):
			create_working_modes.execute()
			create_working_modes.execute()

		for name in names + ["WM Test Mode"]:
			self.assertEqual(frappe.db.count("Working Mode", {"name": name}), 1)
		self.assertEqual(frappe.db.get_value("Working Mode", "WM Test Mode", ["sort_order", "disabled"]), (50, 0))
		# An existing mode keeps what the admins set.
		self.assertEqual(frappe.db.get_value("Working Mode", "Working Alone", ["disabled", "sort_order"]), (1, 99))

	def test_get_working_modes_lists_enabled_modes_in_sort_order(self):
		create_working_modes.execute()
		frappe.db.set_value("Working Mode", "Working in the Team", "disabled", 1)
		frappe.db.set_value("Working Mode", "Working with Customer", "sort_order", 1)

		names = [row.name for row in get_working_modes()]

		self.assertNotIn("Working in the Team", names)
		self.assertEqual(names[:2], ["Working with Customer", "Working Alone"])

	def test_get_working_modes_needs_read_access(self):
		with patch("frappe.has_permission", return_value=False):
			with self.assertRaises(frappe.PermissionError):
				get_working_modes()
