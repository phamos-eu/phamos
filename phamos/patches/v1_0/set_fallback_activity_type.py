"""Enable (or create) Activity Type "Execution" and make it the Fallback Activity Type in Phamos Settings
(phamos/phamos#2409). Runs only when no fallback is set, so it is safe to run twice."""

from phamos.setup.timesheet_activity_type import ensure_fallback_activity_type


def execute():
	ensure_fallback_activity_type()
