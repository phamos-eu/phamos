import { describe, expect, it, vi } from "vitest"
import {
	loadWorkingModes,
	presetWorkingMode,
	resetWorkingModesCache,
	WORKING_MODES_METHOD,
	workingModeOptions,
} from "./workingModes.js"

// Working Mode in the Dev and Sales Action Panels (#2408): the enabled modes from the server,
// instead of the hard-coded list that was sent as Activity Type.
describe("workingModes", () => {
	const rows = [
		{ name: "Working Alone", description: "Solo" },
		{ name: "Working with Customer", description: "" },
	]

	it("turns server rows into options and keeps their order", () => {
		expect(workingModeOptions(rows, (text) => `de:${text}`)).toEqual([
			{ value: "Working Alone", label: "de:Working Alone", description: "de:Solo" },
			{ value: "Working with Customer", label: "de:Working with Customer", description: "" },
		])
		expect(workingModeOptions(null)).toEqual([])
	})

	it("presets only a mode that is offered", () => {
		const options = workingModeOptions(rows)
		expect(presetWorkingMode("Working Alone", options)).toBe("Working Alone")
		expect(presetWorkingMode("Working With Team", options)).toBe("")
		expect(presetWorkingMode("", options)).toBe("")
	})

	it("asks the server once and tries again after a failure", async () => {
		resetWorkingModesCache()
		const failing = vi.fn().mockRejectedValue(new Error("offline"))
		await expect(loadWorkingModes(failing)).rejects.toThrow("offline")
		const call = vi.fn().mockResolvedValue({ message: rows })
		expect(await loadWorkingModes(call)).toEqual(rows)
		expect(await loadWorkingModes(call)).toEqual(rows)
		expect(call).toHaveBeenCalledTimes(1)
		expect(call).toHaveBeenCalledWith({ method: WORKING_MODES_METHOD })
	})

	it("asks again when no mode was enabled", async () => {
		resetWorkingModesCache()
		const call = vi.fn().mockResolvedValueOnce({ message: [] }).mockResolvedValueOnce({ message: rows })
		expect(await loadWorkingModes(call)).toEqual([])
		expect(await loadWorkingModes(call)).toEqual(rows)
		expect(call).toHaveBeenCalledTimes(2)
	})

	it("is not hard-coded in the dialogs any more", async () => {
		const fs = await import("fs")
		const path = await import("path")
		const dir = path.resolve(__dirname, "components")
		for (const file of ["IssueCard.vue", "ProjectCard.vue", "BreakModal.vue", "SessionStopModal.vue", "MeetingModal.vue"]) {
			const source = fs.readFileSync(path.join(dir, file), "utf8")
			expect(source, file).not.toMatch(/Working With Team|ACTIVITY_TYPES|activityTypes/)
			expect(source, file).toMatch(/WorkingModePicker/)
		}
	})
})
