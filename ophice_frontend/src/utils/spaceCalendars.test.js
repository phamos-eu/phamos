import { describe, expect, it } from "vitest"
import { calendarHere, calendarOf, namedSpaces, toggled } from "./spaceCalendars.js"

const space = (name, x, link = {}) => ({ name, x, y: 0, width: 4, height: 4, space_type: "Team Room", space_name: name, ...link })
const sales = space("s1", 0, { link_doctype: "Team", link_name: "Sales" })
const hr = space("s2", 10, { link_doctype: "Department", link_name: "Sales" }) // same name, no mailbox
const own = space("s3", 20)
const office = { ...space("office", 0, { link_doctype: "Team", link_name: "Sales" }), width: 40, height: 40, space_type: "Office" }
const calendars = { "Team:Sales": { calendar: "sales@x", full_name: "Sales" } }
const everywhere = () => true

describe("calendars of spaces (#2482)", () => {
	it("belongs to the record, not to its name alone", () => {
		expect(calendarOf(sales, calendars)).toMatchObject({ user: "sales@x", full_name: "Sales", group: true })
		for (const other of [hr, own, null]) expect(calendarOf(other, calendars)).toBe(null)
		expect(calendarOf(sales, undefined)).toBe(null)
	})

	it("offers the name only where there is a calendar and no fog", () => {
		expect(namedSpaces([sales, hr, own], calendars, everywhere)).toEqual({ s1: calendarOf(sales, calendars) })
		expect(namedSpaces([sales, hr, own], calendars, () => false)).toEqual({})
	})

	it("closes with a second click on the same name, and changes with one on another", () => {
		const [a, b] = [{ user: "sales@x" }, { user: "hr@x" }]
		expect([toggled(null, a), toggled(a, b), toggled(a, { ...a })]).toEqual([a, b, null])
	})

	it("knows the space I stand in, but not the Office under everything", () => {
		const at = (x, clear = everywhere) => calendarHere({ x, y: 1 }, [office, sales, hr], calendars, clear)?.user
		expect([at(1), at(11), at(30)]).toEqual(["sales@x", undefined, undefined])
		expect(at(1, () => false)).toBe(undefined)
		expect(calendarHere(null, [sales], calendars, everywhere)).toBe(null)
	})
})
