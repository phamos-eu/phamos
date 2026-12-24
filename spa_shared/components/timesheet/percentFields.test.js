// Value Add and Percent Billable fields (#2406): "%" outside the field, the number selected on
// focus, Less / More (10 points) for Value Add only. Percent Billable has no buttons: 100 is the
// norm, lowering it stays possible by typing. The Percent Steps table in Phamos Settings is gone.
import fs from "fs"
import path from "path"

const ROOT = path.resolve(__dirname, "../../..")
const read = (file) => fs.readFileSync(path.join(ROOT, file), "utf8")
const exists = (file) => fs.existsSync(path.join(ROOT, file))

const BILLABLE_INPUTS = [
	["spa_shared/components/timesheet/StopTimerDialog.vue", /<PercentInput[^>]*Percent Billable[^>]*>/g],
	["spa_shared/components/timesheet/BreakDialog.vue", /<PercentInput[^>]*Percent Billable[^>]*>/g],
	["phamos/public/js/dev_action_panel/components/IssueCard.vue", /<PercentField[^>]*labels\.percentBillable[^>]*>/g],
	["phamos/public/js/dev_action_panel/components/ProjectCard.vue", /<PercentField[^>]*labels\.percentBillable[^>]*>/g],
	["phamos/public/js/dev_action_panel/components/BreakModal.vue", /<PercentField[^>]*labels\.percentBillable[^>]*>/g],
	["phamos/public/js/dev_action_panel/components/SessionStopModal.vue", /<PercentField[^>]*labels\.percentBillable[^>]*>/g],
]
const FIELDS = ["spa_shared/components/timesheet/PercentInput.vue", "phamos/public/js/dev_action_panel/components/PercentField.vue"]
const DESK = [
	"phamos/phamos/doctype/timesheet_record/timesheet_record.js",
	"phamos/phamos/page/project_action_panel/project_action_panel.js",
]

describe("Value Add and Percent Billable fields", () => {
	it.each(BILLABLE_INPUTS)("%s renders Percent Billable without Less / More", (file, pattern) => {
		const tags = read(file).match(pattern) || []
		expect(tags.length).toBeGreaterThan(0)
		for (const tag of tags) expect(tag).toContain(':buttons="false"')
	})

	it.each(FIELDS)("%s: %% outside the field, Less / More by 10, select on focus", (file) => {
		const source = read(file)
		expect(source).toMatch(/buttons: \{ type: Boolean, default: true \}/)
		expect(source).toMatch(/v-if="buttons"/)
		expect(source).toContain("nudgePercent(modelValue")
		expect(source).toContain('@focus="$event.target.select()"')
		// The % is a sibling of the input, not inside a box around it.
		expect(source).toMatch(/\/>\s*<span[^>]*aria-hidden="true">%<\/span>/)
		expect(source).not.toMatch(/usePercentSteps|percentSteps/)
	})

	it.each(DESK)("%s gives Less / More to Value Add only", (file) => {
		const source = read(file)
		expect(source).toContain("timesheet_percent_field.bundle.js")
		expect(source).toContain('buttons: fieldname === "value_add"')
	})

	it("the Percent Steps table and its loaders are gone", () => {
		for (const file of [
			"phamos/phamos/doctype/timesheet_percent_step/timesheet_percent_step.json",
			"phamos/public/js/timesheet_percent_steps.bundle.js",
			"phamos/public/js/dev_action_panel/percentSteps.js",
			"spa_shared/composables/usePercentSteps.js",
		])
			expect(exists(file)).toBe(false)
		expect(read("phamos/phamos/doctype/phamos_settings/phamos_settings.json")).not.toContain("timesheet_percent_steps")
	})
})
