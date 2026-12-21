import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { effectScope, reactive } from "vue"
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
		let state
		try { state = scope.run(() => GuestView.setup(reactive({}), { emit() {}, expose() {}, attrs: {}, slots: {} })) } catch (e) { console.log("STACK", e.stack); throw e }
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
