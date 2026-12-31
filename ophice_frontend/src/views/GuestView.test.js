import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { effectScope, nextTick, reactive } from "vue"
import { visitLeft } from "../utils/guestVisit.js"

// #2450: guests see the same full-window map with the same camera as the employees.
// This runs GuestView's <script setup> on its own, with the browser bits it touches stubbed.

vi.mock("frappe-ui", () => ({ Button: {}, FeatherIcon: {}, FormControl: {}, call: vi.fn(), toast: vi.fn() }))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text) => text }))
vi.mock("../components/GuestChat.vue", () => ({ default: {} }))
vi.mock("../components/VideoCall.vue", () => ({ default: {} }))
vi.mock("../components/ChipFigure.vue", () => ({ default: {} }))
const cameraOptions = []
vi.mock("../composables/useMapCamera.js", async (importOriginal) => {
	const real = await importOriginal()
	return {
		useMapCamera: (options) => {
			cameraOptions.push(options)
			return real.useMapCamera(options)
		},
	}
})

function stubBrowser() {
	vi.stubGlobal("window", { innerWidth: 1440, innerHeight: 900, matchMedia: () => ({ matches: false }), addEventListener() {}, removeEventListener() {} })
	vi.stubGlobal("localStorage", { getItem: () => null, setItem() {} })
	vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} })
}

describe("GuestView on the employees' map (#2450)", () => {
	beforeEach(() => {
		vi.resetModules()
		cameraOptions.length = 0
		vi.spyOn(console, "warn").mockImplementation(() => {})
		stubBrowser()
	})
	afterEach(() => {
		vi.unstubAllGlobals()
		vi.restoreAllMocks()
	})

	it("draws the map with useMapCamera: tile, pan and zoom come from the camera", async () => {
		const { default: GuestView } = await import("./GuestView.vue")
		const scope = effectScope()
		const state = scope.run(() => GuestView.setup(reactive({}), { emit() {}, expose() {}, attrs: {}, slots: {} }))
		expect(cameraOptions).toHaveLength(1)
		const options = cameraOptions[0]
		// The big map's zoom rules (#2431), and the cards' room (#2449).
		expect(options.fillHeight).toBe(true)
		expect(options.fitWorld).toBe(true)
		expect(typeof options.insets).toBe("function")
		// Inside the visit, the size of a tile is the camera's.
		state.space.value = { cols: 40, rows: 25, areas: [], others: [] }
		state.view.width = 1440
		state.view.height = 900
		expect(state.tile.value).toBe(state.cam.tile.value)
		expect(state.tile.value).toBeGreaterThan(0)
		// Zooming in through the camera makes the tiles bigger.
		const before = state.tile.value
		state.cam.setZoom(2)
		expect(state.tile.value).toBeGreaterThan(before)
		expect(state.canvasStyle.value.transform).toMatch(/^translate3d\(/)
		scope.stop()
	})
})

describe("ending a visit (#2450)", () => {
	beforeEach(() => {
		vi.resetModules()
		vi.spyOn(console, "warn").mockImplementation(() => {})
		stubBrowser()
	})
	afterEach(() => {
		vi.unstubAllGlobals()
		vi.restoreAllMocks()
	})

	it("asks for a second click, and an answer still on its way brings nobody back", async () => {
		const { call } = await import("frappe-ui")
		let answerLate
		call.mockImplementation((method) => {
			if (method.endsWith("guest_space")) return new Promise((resolve) => (answerLate = resolve))
			if (method.endsWith("start_check")) return Promise.resolve({ challenge: "c", door: 0.5 })
			return Promise.resolve(true)
		})
		const { default: GuestView } = await import("./GuestView.vue")
		const scope = effectScope()
		const state = scope.run(() => GuestView.setup(reactive({}), { emit() {}, expose() {}, attrs: {}, slots: {} }))
		state.space.value = { cols: 40, rows: 25, areas: [], others: [], room: null }
		const polling = state.poll()
		await state.endVisit()
		// One click only asks.
		expect(state.space.value).not.toBeNull()
		expect(call.mock.calls.some(([m]) => m.endsWith("guest_leave"))).toBe(false)
		await state.endVisit()
		expect(state.space.value).toBeNull()
		expect(call.mock.calls.some(([m]) => m.endsWith("guest_leave"))).toBe(true)
		// The poll sent before the end answers now: the guest stays at the entrance.
		answerLate({ cols: 40, rows: 25, areas: [], others: [], me: { x: 1, y: 1 } })
		await polling
		expect(state.space.value).toBeNull()
		scope.stop()
	})
})

describe("time left of a visit (#2450)", () => {
	it("is short, in whole minutes rounded up", () => {
		expect(visitLeft(41950)).toBe("11 h 40 min")
		expect(visitLeft(3600)).toBe("1 h")
		expect(visitLeft(61)).toBe("2 min")
		expect(visitLeft(5)).toBe("1 min")
		expect(visitLeft(0)).toBe("1 min")
		expect(visitLeft(undefined)).toBe("")
		expect(visitLeft(-3)).toBe("")
	})
})

describe("talks between visitors (#2444)", () => {
	beforeEach(() => {
		vi.resetModules()
		vi.spyOn(console, "warn").mockImplementation(() => {})
		stubBrowser()
	})
	afterEach(() => {
		vi.unstubAllGlobals()
		vi.restoreAllMocks()
	})

	it("are offered, and named in the privacy text, on the open floor only", async () => {
		const { default: GuestView } = await import("./GuestView.vue")
		const scope = effectScope()
		const state = scope.run(() => GuestView.setup(reactive({}), { emit() {}, expose() {}, attrs: {}, slots: {} }))
		const visitor = { user: "guest:b", guest: true }
		for (const open_floor of [false, true]) {
			state.info.value = { open: true, title: "Lobby", open_floor }
			state.space.value = { cols: 40, rows: 25, areas: [], others: [visitor], talks: [], open_floor }
			expect(state.canAsk(visitor)).toBe(open_floor)
			expect(state.privacyText.value.includes("both agree to talk")).toBe(open_floor)
		}
		expect(state.canAsk({ user: "staff:a", guest: false })).toBe(false)
		scope.stop()
	})
})

describe("fog of war for a visit (#2486)", () => {
	beforeEach(() => {
		vi.resetModules()
		vi.spyOn(console, "warn").mockImplementation(() => {})
		stubBrowser()
		vi.stubGlobal("requestAnimationFrame", () => 1)
		vi.stubGlobal("cancelAnimationFrame", () => {})
	})
	afterEach(() => {
		vi.unstubAllGlobals()
		vi.restoreAllMocks()
	})
	const LOBBY = { name: "lobby", home: true, x: 10, y: 10, width: 4, height: 3 }
	const GARDEN = { name: "garden", home: false, x: 60, y: 40, width: 8, height: 6 }
	const near = { user: "anon:1", x: 14, y: 12 }
	const far = { user: "anon:2", x: 62, y: 42 }
	const visit = (fog) => ({
		cols: 100, rows: 60, me: { user: "guest:a", x: 11, y: 11 }, open_floor: true, areas: [LOBBY, GARDEN], walls: [{ name: "w", x: 30, y: 30, width: 4, height: 4 }],
		others: [near, far], talks: [], room: null, fog,
	})

	it("shows the arrival place and who is near; the next visit starts in fog again", async () => {
		const { default: GuestView } = await import("./GuestView.vue")
		const scope = effectScope()
		const state = scope.run(() => GuestView.setup(reactive({}), { emit() {}, expose() {}, attrs: {}, slots: {} }))
		const seen = () => [state.shownAreas.value.map((a) => a.name), state.shownOthers.value.map((o) => o.user), state.shownWalls.value.length]
		state.comeIn(visit(null))
		expect(seen()).toEqual([["lobby", "garden"], ["anon:1", "anon:2"], 1])
		state.exitVisit()
		state.comeIn(visit({ radius: 5, land: null }))
		expect(seen()).toEqual([["lobby"], ["anon:1"], 0])
		// Next to someone in the garden: met, so they stay in sight from the lobby.
		state.me.x = 61
		state.me.y = 42
		await nextTick()
		state.meetNearby()
		state.me.x = 11
		state.me.y = 11
		await nextTick()
		expect(seen()).toEqual([["lobby", "garden"], ["anon:1", "anon:2"], 0])
		state.exitVisit()
		state.comeIn(visit({ radius: 5, land: null }))
		expect(seen()).toEqual([["lobby"], ["anon:1"], 0])
		state.exitVisit()
		scope.stop()
	})
})
