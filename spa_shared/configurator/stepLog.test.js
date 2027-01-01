// The configurator's step log (#2543): what one visit reports.
import { createStepLog } from "./stepLog.js"
import { webcrypto } from "node:crypto"

// Browsers have it everywhere; the Node that runs these tests may not.
if (!globalThis.crypto) globalThis.crypto = webcrypto

function visit() {
	const rows = []
	const clock = { ms: 0 }
	const log = createStepLog({ send: (row) => rows.push(row), language: "de", now: () => clock.ms })
	return { rows, log, wait: (seconds) => (clock.ms += seconds * 1000) }
}
const short = (rows) => rows.map((r) => [r.stage, r.outcome, r.seconds])

describe("step log", () => {
	it("reports every stage that is left, with its time and how it ended", () => {
		const { rows, log, wait } = visit()
		log.move("A")
		expect(rows).toEqual([]) // nothing is left yet
		wait(20)
		log.move("B")
		log.move("B") // the next question of the same stage
		wait(65.4)
		log.move("C")
		wait(5)
		log.move("B")
		wait(3)
		log.move("H")
		wait(40)
		log.leave("Sent")
		expect(short(rows)).toEqual([
			["A", "Continued", 20],
			["B", "Continued", 65],
			["C", "Went Back", 5],
			["B", "Continued", 3],
			["H", "Sent", 40],
		])
	})

	it("sends nothing else, and one code per page", () => {
		const { rows, log } = visit()
		log.move("A")
		log.move("B")
		log.leave("Left the Page")
		for (const row of rows) expect(Object.keys(row).sort()).toEqual(["language", "outcome", "seconds", "session_code", "stage"])
		expect(rows[0].session_code).toMatch(/^[0-9a-f]{32}$/)
		expect(rows[1].session_code).toBe(rows[0].session_code)
		const other = visit()
		other.log.move("A")
		other.log.leave("Left the Page")
		expect(other.rows[0].session_code).not.toBe(rows[0].session_code)
	})

	it("counts only the time the page is visible", () => {
		const { rows, log, wait } = visit()
		log.move("A")
		wait(10)
		log.setVisible(false)
		log.setVisible(false)
		wait(3600)
		log.setVisible(true)
		wait(5)
		log.move("B")
		log.setVisible(false)
		wait(100)
		log.leave("Left the Page") // closed in the background
		expect(short(rows)).toEqual([["A", "Continued", 15], ["B", "Left the Page", 0]])
	})

	it("closing the page after sending reports nothing more; going on does", () => {
		const { rows, log, wait } = visit()
		log.move("H")
		log.leave("Sent")
		log.leave("Left the Page")
		expect(rows).toHaveLength(1)
		wait(50)
		log.move("B")
		wait(2)
		log.leave("Left the Page")
		expect(short(rows)).toEqual([["H", "Sent", 0], ["B", "Left the Page", 2]])
	})
})
