import { effectScope, nextTick, ref } from "vue"
import { afterEach, describe, expect, it, vi } from "vitest"
import { askLabel } from "@spa/calendar/sharing.js"
import { usePeopleCalendars } from "@spa/calendar/usePeopleCalendars.js"
import { useSharing } from "@spa/calendar/useSharing.js"

vi.mock("@spa/utils/notify.js", () => ({ notify: { error: vi.fn() } }))

// My Calendar with its Sharing panel, from spa_shared; tested here because the tests beside it run without Vue.
const SALES = "sales@example.com"
let scope

/** The page with a team beside the week, and a server that knows what I may see (`level`, `requested`). */
async function page({ open = true, decidesMyself = false } = {}) {
	const team = { calendar: SALES, full_name: "Sales", connected: true, level: "none", requested: false }
	const calls = []
	const server = {
		get_calendars: () => ({ people: [{ ...team, available: false, loading: false, entries: [] }], days_off: [] }),
		my_access: () => ({ requests: [], shares: [], groups: [], calendars: [{ ...team }] }),
		ask: () => {
			Object.assign(team, decidesMyself ? { level: "details" } : { requested: true })
			return { requested: !decidesMyself, share: null }
		},
	}
	const call = async (method) => {
		const name = method.split(".").pop()
		calls.push(name)
		return server[name]()
	}
	const sharingOpen = ref(false)
	scope = effectScope()
	const parts = scope.run(() => {
		const others = usePeopleCalendars({ call, socket: null, calendars: ref([SALES]), days: ref(["2026-12-07", "2026-12-13"]) })
		return { others, ...useSharing({ call, others, sharing: ref({ requests: 0 }), open: sharingOpen }) }
	})
	sharingOpen.value = open
	const settle = async () => {
		await nextTick()
		await new Promise((resolve) => setTimeout(resolve))
	}
	await settle()
	const labels = () => [parts.others.rows.value[0], parts.access.value?.calendars[0]].map((row) => row && askLabel(row))
	return { ...parts, calls, server, settle, labels, sharingOpen }
}
const askInPanel = ({ ask }, done = () => {}) => ask({ calendar: SALES }, { reason: "", showMine: false }, done)

afterEach(() => scope.stop())

describe("the row beside the week and the Sharing panel (#2482)", () => {
	it("asked in the row, the panel says so too", async () => {
		const it_ = await page()
		expect(it_.labels()).toEqual(["Ask for access", "Ask for access"])
		await it_.askFor({ id: SALES })
		expect(it_.labels()).toEqual(["", ""])
		await it_.settle()
		expect(it_.labels()).toEqual(["", ""])
	})

	it("asked in the panel, the row says so too", async () => {
		const it_ = await page()
		await askInPanel(it_)
		expect(it_.labels()).toEqual(["", ""])
		expect(it_.others.rows.value[0].requested).toBe(true)
	})

	it("a list asked for before my request does not undo it", async () => {
		const it_ = await page()
		const old = it_.server.my_access()
		let answer
		const { my_access } = it_.server
		it_.server.my_access = () => new Promise((resolve) => (answer = resolve))
		it_.loadAccess()
		it_.server.my_access = my_access
		await it_.askFor({ id: SALES })
		answer(old)
		await it_.settle()
		expect(it_.labels()).toEqual(["", ""])
	})

	it("a panel that is closed asks for nothing, and is right when it opens again", async () => {
		const it_ = await page()
		it_.sharingOpen.value = false
		await it_.settle()
		const before = it_.calls.length
		await it_.askFor({ id: SALES })
		await it_.settle()
		expect(it_.calls.slice(before)).toEqual(["ask"])
		expect(it_.labels()).toEqual(["", ""])
	})

	it("both show at once what I decide about myself, wherever I ask", async () => {
		for (const ask of [(it_) => it_.askFor({ id: SALES }), askInPanel]) {
			const it_ = await page({ decidesMyself: true })
			await ask(it_)
			await it_.settle()
			expect([it_.others.rows.value[0].level, it_.access.value.calendars[0].level]).toEqual(["details", "details"])
			scope.stop()
		}
	})
})
