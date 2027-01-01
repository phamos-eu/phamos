// Run with `yarn test:spa` (vitest globals, see personal_frontend/vitest.config.js).
import { closedShare, isLate, lastSynced, totals } from "./milestones.js"

describe("milestones", () => {
	it("counts the closed share and the totals", () => {
		expect(closedShare({ open: 2, closed: 1 })).toBe(33)
		expect(closedShare({ open: 0, closed: 0 })).toBe(0)
		expect(totals([{ open: 2, closed: 1 }, { open: 0, closed: 4 }])).toEqual({ open: 2, closed: 5 })
	})

	it("is late only past the due date and while open", () => {
		expect(isLate({ state: "active", due_date: "2026-12-31" }, "2027-01-01")).toBe(true)
		expect(isLate({ state: "active", due_date: "2027-01-01" }, "2027-01-01")).toBe(false)
		expect(isLate({ state: "closed", due_date: "2026-12-31" }, "2027-01-01")).toBe(false)
		expect(isLate({ state: "active", due_date: null }, "2027-01-01")).toBe(false)
	})

	it("names the oldest sync, and none when a project never synced", () => {
		expect(lastSynced([{ last_synced: "2027-01-01 10:00:00" }, { last_synced: "2027-01-01 08:00:00" }])).toBe("2027-01-01 08:00:00")
		expect(lastSynced([{ last_synced: "2027-01-01 10:00:00" }, { last_synced: null }])).toBe(null)
		expect(lastSynced([])).toBe(null)
	})
})
