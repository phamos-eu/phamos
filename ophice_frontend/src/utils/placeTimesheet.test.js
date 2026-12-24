import { describe, expect, it } from "vitest"
import { parseProjects, placeOf, withProject } from "./placeTimesheet.js"

const spaces = [{ name: "s1", x: 0, y: 0, width: 10, height: 10 }]
const areas = [
	{ name: "a1", kind: "Meeting", x: 1, y: 1, width: 3, height: 3 },
	{ name: "start", kind: "Start", x: 5, y: 1, width: 3, height: 3 },
	{ name: "vault", kind: "Meeting", closed: 1, x: 1, y: 6, width: 3, height: 3 },
]
const at = (x, y) => placeOf({ x, y }, areas, spaces)

describe("where I stand, for the timesheet (#2493)", () => {
	it("is the area, else the open floor of the space, else nowhere", () => {
		expect(at(2, 2)).toEqual({ key: "area:a1", area: "a1", space: null, remembers: true })
		expect(at(8.6, 8.6)).toEqual({ key: "space:s1", area: null, space: "s1", remembers: false })
		expect(at(20, 20)).toBeNull()
		expect(placeOf(null, areas, spaces)).toBeNull()
	})

	it("remembers no project where everyone arrives, and says nothing in an area closed to me", () => {
		expect(at(6, 2).remembers).toBe(false)
		expect(at(2, 7)).toBeNull()
	})
})

describe("my last project per area", () => {
	it("keeps the one used last, and forgets the areas not used for longest", () => {
		let stored = {}
		for (let i = 0; i < 50; i++) stored = withProject(stored, `area-${i}`, `P${i}`)
		stored = withProject(stored, "area-0", "P-new")
		stored = withProject(stored, "one more", "P1")
		expect(Object.keys(stored)).toHaveLength(50)
		expect(stored["area-0"]).toBe("P-new")
		expect(stored["area-1"]).toBeUndefined()
	})

	it("reads something broken as nothing", () => {
		for (const raw of [null, "", "nonsense", "[1]", "null", "3"]) expect(parseProjects(raw)).toEqual({})
		expect(parseProjects('{"a1":"P1"}')).toEqual({ a1: "P1" })
	})
})
