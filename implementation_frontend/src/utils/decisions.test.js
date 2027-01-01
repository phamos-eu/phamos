// Run with `yarn test:spa` (vitest globals, see personal_frontend/vitest.config.js).
import { AWAITING, doneMessage, formatValue, groupChanges, isOrderInForce, reasonFor, shiftDays, shiftLabel, targetRoute, valueLines } from "./decisions.js"

const change = (name, status, waiting_for = null, extra = {}) => ({ name, status, waiting_for, actions: [], values: [], ...extra })

describe("groupChanges", () => {
	const changes = [
		change("C1", "Proposed", "customer"),
		change("C2", "Proposed", "phamos"),
		change("C3", AWAITING, "customer"),
		change("C4", "Disputed", "phamos"),
		change("C5", "Agreed", null),
		change("C6", "Applied"),
		change("C7", "Rejected"),
		change("C8", "Withdrawn"),
	]
	const names = (list) => list.map((c) => c.name)

	it("puts what waits for the viewer first, the other side's open ones next, then the history", () => {
		const staff = groupChanges(changes, "phamos")
		expect([names(staff.mine), names(staff.others), names(staff.history)]).toEqual([
			["C2", "C4"],
			["C1", "C3", "C5"],
			["C6", "C7", "C8"],
		])
		const customer = groupChanges(changes, "customer")
		expect([names(customer.mine), names(customer.others)]).toEqual([
			["C1", "C3"],
			["C2", "C4", "C5"],
		])
	})

	it("shows everything as open or history to a viewer who can't decide", () => {
		expect(groupChanges(changes, null).mine).toEqual([])
		expect(groupChanges(null, "phamos")).toEqual({ mine: [], others: [], history: [] })
	})
})

describe("values", () => {
	it("formats dates, levels, lists and empty values", () => {
		expect(formatValue("target_date", "2027-02-19")).toBe("19 Feb 2027")
		expect(formatValue("target_level", 4)).toBe("L4")
		expect(formatValue("estimate_to", 60)).toBe("60 h")
		expect(formatValue("estimate_to", 0)).toBe("—")
		expect(formatValue("ranking", ["F-2", "F-1"])).toBe("F-2, F-1")
		expect(formatValue("priority", null)).toBe("—")
		expect(formatValue("priority", "High")).toBe("High")
	})

	it("gives a date's shift in days, and none for other values", () => {
		expect(shiftDays("2027-02-05", "2027-02-19")).toBe(14)
		expect(shiftDays("2027-02-19", "2027-02-05")).toBe(-14)
		expect(shiftDays(2, 4)).toBeNull()
		expect(shiftDays(null, "2027-02-05")).toBeNull()
		expect([shiftLabel(14), shiftLabel(-3), shiftLabel(0), shiftLabel(null)]).toEqual(["+14 d", "-3 d", "", ""])
	})

	it("leaves out a value that only repeats the record's title", () => {
		const added = { target: { label: "Price lists" }, values: [{ field: "title", label: "Title", old: null, new: "Price lists" }] }
		expect(valueLines(added)).toEqual([])
		const renamed = { target: { label: "Price lists" }, values: [{ field: "title", label: "Title", old: "Prices", new: "Price lists" }] }
		expect(valueLines(renamed).map((l) => l.old)).toEqual(["Prices"])
	})

	it("turns a change's values into lines", () => {
		const lines = valueLines({
			values: [
				{ field: "target_date", label: "Target Date", old: "2027-02-05", new: "2027-02-19" },
				{ field: "target_level", label: "Target Level", old: 3, new: 4 },
			],
		})
		expect(lines).toEqual([
			{ field: "target_date", label: "Target Date", old: "5 Feb 2027", new: "19 Feb 2027", shift: 14 },
			{ field: "target_level", label: "Target Level", old: "L3", new: "L4", shift: null },
		])
	})
})

describe("targetRoute", () => {
	const target = (doctype, name) => ({ target: { doctype, name } })

	it("opens a chapter on the Roadmap and a feature in its panel", () => {
		expect(targetRoute(target("Implementation Chapter", "CH-1"), "IMP")).toEqual({
			name: "Roadmap",
			params: { implementation: "IMP" },
			query: { chapter: "CH-1" },
		})
		expect(targetRoute(target("Implementation Feature", "F-1"), "IMP")).toEqual({
			name: "FeatureDetail",
			params: { implementation: "IMP", feature: "F-1" },
		})
		expect(targetRoute(target("Implementation Release", "R-1"), "IMP").name).toBe("Features")
		expect(targetRoute(target("Implementation", "IMP"), "IMP").name).toBe("Overview")
	})
})

describe("decisions", () => {
	it("asks a reason to reject and dispute, offers one to withdraw, none to agree and confirm", () => {
		expect(["agree", "reject", "withdraw", "confirm", "dispute", "unknown"].map(reasonFor)).toEqual([
			null,
			"required",
			"optional",
			null,
			"required",
			null,
		])
	})

	it("says what happened after an agreement, applied or waiting for its meeting", () => {
		expect(doneMessage("agree", "Applied")).toBe("Agreed. The change is applied.")
		expect(doneMessage("agree", "Agreed")).toMatch("Planning meeting")
		expect(doneMessage("reject", "Rejected")).toBe("Rejected.")
	})
})

describe("an order of chapters or milestones", () => {
	const order = (doctype, extra = {}) => ({ change_type: "Rank", target: { doctype, name: "X" }, applied_on: "2027-01-01 10:00:00", ...extra })

	it("leads to the Milestones page, a release's ranking to the features", () => {
		expect(targetRoute(order("Implementation"), "IMP").name).toBe("Milestones")
		expect(targetRoute(order("Implementation Chapter"), "IMP").name).toBe("Milestones")
		expect(targetRoute(order("Implementation Release"), "IMP").name).toBe("Features")
	})

	it("can be followed from once it applied", () => {
		expect(isOrderInForce(order("Implementation"))).toBe(true)
		expect(isOrderInForce(order("Implementation", { applied_on: null }))).toBe(false)
		expect(isOrderInForce(order("Implementation Release"))).toBe(false)
	})

	it("shows each move as old and new place", () => {
		const lines = valueLines({ target: { label: "Order of chapters" }, values: [{ field: "C1", label: "Launch", old: 3, new: 1 }] })
		expect(lines).toEqual([{ field: "C1", label: "Launch", old: "3", new: "1", shift: null }])
	})
})
