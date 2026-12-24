"""Old working-mode Activity Types become the Working Mode; drafts get the Fallback Activity Type
(phamos/phamos#2410). Submitted Timesheets keep their Activity Type, rates and amounts. Safe to run
twice. See phamos.setup.timesheet_migration; its dry_run reports first without changing anything."""

from phamos.setup.timesheet_migration import migrate


def execute():
	migrate()
