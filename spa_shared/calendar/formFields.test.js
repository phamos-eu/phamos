import { problemOf } from "./edit.js"
import { fieldsOf, movedEnd, valuesFrom } from "./formFields.js"

const VALUES = {
	title: "Lunch",
	location: "",
	description: "",
	private: false,
	allDay: false,
	start: new Date(2026, 11, 24, 23, 30),
	end: new Date(2026, 11, 25, 0, 45),
}

describe("fields of the appointment form", () => {
	it("give back the values they were made from", () => {
		expect(valuesFrom(fieldsOf(VALUES))).toEqual(VALUES)
		const whole = { ...VALUES, allDay: true, start: new Date(2026, 11, 24), end: new Date(2026, 11, 26) }
		expect(valuesFrom(fieldsOf(whole))).toEqual(whole)
	})

	it("offer hours when a whole day gets a time", () => {
		const whole = { ...VALUES, allDay: true, start: new Date(2026, 11, 24), end: new Date(2026, 11, 24) }
		const now = valuesFrom({ ...fieldsOf(whole), allDay: false })
		expect([now.start.getHours(), now.end.getHours()]).toEqual([9, 10])
	})

	it("half typed are never a date", () => {
		for (const half of [{ startDay: "" }, { startDay: "0202-12-24" }, { startTime: "" }, { endTime: "1" }]) {
			expect(problemOf(valuesFrom({ ...fieldsOf(VALUES), ...half }))).toBe("Please enter a date and a time.")
		}
	})

	it("move the end along with the start", () => {
		const fields = fieldsOf(VALUES)
		expect(movedEnd({ ...fields, startDay: "2026-12-30" }, "2026-12-24", "23:30")).toEqual({ endDay: "2026-12-31", endTime: "00:45" })
		expect(movedEnd({ ...fields, startTime: "22:00" }, "2026-12-24", "23:30")).toEqual({ endDay: "2026-12-24", endTime: "23:15" })
		expect(movedEnd({ ...fields, startDay: "" }, "2026-12-24", "23:30")).toEqual({})
		expect(movedEnd({ ...fields, allDay: true, startDay: "2026-12-26" }, "2026-12-24", "23:30")).toEqual({ endDay: "2026-12-27" })
	})
})
