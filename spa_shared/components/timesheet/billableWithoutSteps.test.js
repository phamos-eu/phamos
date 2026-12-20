// Percent Billable shows no step buttons (#2406): 100 is the norm, and lowering it stays possible by
// typing a number, without inviting it with one-click choices. Value Add keeps its steps.
import fs from "fs"
import path from "path"

const ROOT = path.resolve(__dirname, "../../..")
const read = (file) => fs.readFileSync(path.join(ROOT, file), "utf8")

const VUE_DIALOGS = [
	["spa_shared/components/timesheet/StopTimerDialog.vue", /<PercentInput[^>]*Percent Billable[^>]*>/g],
	["spa_shared/components/timesheet/BreakDialog.vue", /<PercentInput[^>]*Percent Billable[^>]*>/g],
	["phamos/public/js/dev_action_panel/components/IssueCard.vue", /<PercentField[^>]*labels\.percentBillable[^>]*>/g],
	["phamos/public/js/dev_action_panel/components/ProjectCard.vue", /<PercentField[^>]*labels\.percentBillable[^>]*>/g],
	["phamos/public/js/dev_action_panel/components/BreakModal.vue", /<PercentField[^>]*labels\.percentBillable[^>]*>/g],
	["phamos/public/js/dev_action_panel/components/SessionStopModal.vue", /<PercentField[^>]*labels\.percentBillable[^>]*>/g],
]

describe("Percent Billable without steps", () => {
	it.each(VUE_DIALOGS)("%s renders Percent Billable without steps", (file, pattern) => {
		const tags = read(file).match(pattern) || []
		expect(tags.length).toBeGreaterThan(0)
		for (const tag of tags) expect(tag).toContain(':steps="false"')
	})

	it("the percent fields hide their steps when asked", () => {
		for (const file of [
			"spa_shared/components/timesheet/PercentInput.vue",
			"phamos/public/js/dev_action_panel/components/PercentField.vue",
		]) {
			const source = read(file)
			expect(source).toMatch(/steps: \{ type: Boolean, default: true \}/)
			expect(source).toMatch(/v-if="steps"/)
		}
	})

	it.each([
		"phamos/phamos/doctype/timesheet_record/timesheet_record.js",
		"phamos/phamos/page/project_action_panel/project_action_panel.js",
	])("%s attaches steps to Value Add only", (file) => {
		const source = read(file)
		expect(source).toContain("percent_steps")
		expect(source).not.toMatch(/\["value_add", "percent_billable"\]/)
	})
})
