import { collect, collected, discard, hasCollected } from "./collection.js"
import { emptyAnswers, loadProgress, markSkipped, saveProgress, setDepth } from "./model.js"

const offered = [
	{ name: "Accounting", title: "Buchhaltung", kind: "ERPNext module" },
	{ name: "CRM", title: "CRM", kind: "ERPNext module" },
]

function memory() {
	const data = {}
	return { getItem: (key) => data[key] ?? null, setItem: (key, value) => (data[key] = value), removeItem: (key) => delete data[key] }
}

describe("collecting on the website (#2609)", () => {
	it("starts empty, adds in order, and never twice", () => {
		const storage = memory()
		expect(hasCollected(storage)).toBe(false)
		for (const name of ["CRM", "Accounting", "CRM"]) expect(collect(storage, name, offered)).toBe(true)
		expect(collected(storage, offered).map((entry) => entry.title)).toEqual(["CRM", "Buchhaltung"])
		expect(hasCollected(storage)).toBe(true)
	})

	it("keeps the answers and the question the visitor stopped at", () => {
		const storage = memory()
		const answers = emptyAnswers()
		setDepth(answers, "Accounting", 8)
		markSkipped(answers, "hosting")
		answers.answers.wish = "Less Excel"
		saveProgress(storage, answers, "sla")
		collect(storage, "CRM", offered)
		discard(storage, "Accounting")
		const saved = loadProgress(storage)
		expect(saved.screen).toBe("sla")
		expect(saved.answers.answers.wish).toBe("Less Excel")
		expect(saved.answers.skipped).toEqual(["hosting"])
		expect(saved.answers.modules.map((row) => row.module)).toEqual(["CRM"])
	})

	it("says no to what is not offered, and when the browser doesn't store", () => {
		const storage = memory()
		expect(collect(storage, "Unknown", offered)).toBe(false)
		expect(hasCollected(storage)).toBe(false)
		const blocked = { getItem: () => null, setItem: () => { throw new Error("blocked") } }
		expect(collect(blocked, "CRM", offered)).toBe(false)
	})

	it("doesn't show a module that is no longer offered", () => {
		const storage = memory()
		collect(storage, "CRM", offered)
		expect(collected(storage, offered.slice(0, 1))).toEqual([])
	})
})
