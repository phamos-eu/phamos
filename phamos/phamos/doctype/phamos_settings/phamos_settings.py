# Copyright (c) 2023, phamos.eu and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import to_timedelta

from phamos.phamos.working_day import DEFAULT_END, DEFAULT_START


class phamosSettings(Document):
	def validate(self):
		self.validate_working_day()

	def validate_working_day(self):
		"""The working day (#371) starts before it ends; an empty field counts with its default."""
		start = to_timedelta(self.working_day_start) if self.working_day_start else DEFAULT_START
		end = to_timedelta(self.working_day_end) if self.working_day_end else DEFAULT_END
		if start >= end:
			frappe.throw(_("The working day must start before it ends."))

	def before_save(self):
		self._sync_mattermost_scheduler()
		self._sync_raven_scheduler()

	def _sync_mattermost_scheduler(self):
		job_name = "mattermost_daily_thread.create_mattermost_thread"
		if not frappe.db.exists("Scheduled Job Type", job_name):
			return

		cron_doc = frappe.get_doc("Scheduled Job Type", job_name)
		cron_doc.stopped = 0 if self.enable_daily_thread_creation else 1

		if self.thread_posting_hour:
			cron_doc.cron_format = f"0 {self.thread_posting_hour} * * 1-5"

		cron_doc.save(ignore_permissions=True)

	def _sync_raven_scheduler(self):
		job_name = "raven_daily_thread.create_raven_thread"
		if not frappe.db.exists("Scheduled Job Type", job_name):
			return

		cron_doc = frappe.get_doc("Scheduled Job Type", job_name)
		cron_doc.stopped = 0 if self.enable_raven_daily_thread else 1

		hour = self.thread_posting_hour_raven or 6
		cron_doc.cron_format = f"0 {hour} * * 1-5"
		cron_doc.save(ignore_permissions=True)
