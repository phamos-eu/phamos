// Activity Type is not asked any more (#2409): every Timesheet Record gets the Fallback Activity
// Type from Phamos Settings. No timesheet dialog may bring the select back or send one.
import fs from "fs"
import path from "path"

const ROOT = path.resolve(__dirname, "../../..")
const DIALOGS = [
	"spa_shared/components/timesheet/StopTimerDialog.vue",
	"spa_shared/components/timesheet/BreakDialog.vue",
	"spa_shared/components/timesheet/TimerControl.vue",
	"phamos/phamos/page/project_action_panel/project_action_panel.js",
	"phamos/public/js/time_sheet_dialog.js",
	"phamos/public/js/dev_action_panel/App.vue",
	"phamos/public/js/dev_action_panel/components/IssueCard.vue",
	"phamos/public/js/dev_action_panel/components/ProjectCard.vue",
	"phamos/public/js/dev_action_panel/components/BreakModal.vue",
	"phamos/public/js/dev_action_panel/components/SessionStopModal.vue",
]

describe("timesheet dialogs", () => {
	it.each(DIALOGS)("%s does not ask for or send an activity type", (file) => {
		const source = fs.readFileSync(path.join(ROOT, file), "utf8")
		expect(source).not.toMatch(/activity_type|activityType|default_activity_type|options: "Activity Type"/)
	})
})
