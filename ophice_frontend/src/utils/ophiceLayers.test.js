import { readFileSync, readdirSync, statSync } from "node:fs"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import { describe, expect, it } from "vitest"
import { LAYERS, layer } from "./ophiceLayers.js"
import { meetingPlaces } from "./meetingPlaces.js"

const SRC = fileURLToPath(new URL("..", import.meta.url))

function cssLayers() {
	const css = readFileSync(join(SRC, "main.css"), "utf8")
	return [...css.matchAll(/--ophice-z-([a-z-]+):\s*(-?\d+)\s*;/g)].map((m) => [m[1], Number(m[2])])
}

function vueFiles(dir) {
	return readdirSync(dir).flatMap((name) => {
		const path = join(dir, name)
		if (statSync(path).isDirectory()) return vueFiles(path)
		return name.endsWith(".vue") ? [path] : []
	})
}

// One layer order (#2447).
describe("the z-index scale", () => {
	it("main.css defines every layer, in order, with the values of ophiceLayers.js", () => {
		expect(cssLayers()).toEqual(LAYERS.map(([name, value]) => [name, value]))
	})

	it("has no duplicates and leaves room for steps within a layer", () => {
		const values = LAYERS.map(([, value]) => value)
		expect(new Set(values).size).toBe(values.length)
		for (let i = 1; i < values.length; i++) expect(values[i] - values[i - 1]).toBeGreaterThanOrEqual(10)
	})

	it("main.css has a class per layer", () => {
		const css = readFileSync(join(SRC, "main.css"), "utf8")
		for (const [name] of LAYERS) expect(css).toMatch(new RegExp(`\\.ophice-z-${name}\\s*{\\s*z-index:\\s*var\\(--ophice-z-${name}\\)`))
	})

	it("gives a layer, or a step within it, as a CSS value", () => {
		expect(layer("cards")).toBe("var(--ophice-z-cards)")
		expect(layer("over-cockpit", 1)).toBe("calc(var(--ophice-z-over-cockpit) + 1)")
		expect(() => layer("sky")).toThrow()
		expect(() => layer("cards", 10)).toThrow()
	})

	it("no component sets an arbitrary z-index class like z-[61]", () => {
		const offenders = vueFiles(SRC).filter((file) => /\bz-\[\d+\]/.test(readFileSync(file, "utf8")))
		expect(offenders).toEqual([])
	})
})

describe("meetingPlaces", () => {
	const window = { width: 1440, height: 900 }
	const opts = { leftW: 320, cols: 40, rows: 25, mapBig: false, pad: 16 }

	it("measures from the window's edge", () => {
		const places = meetingPlaces(window, opts)
		expect(places.chat.left).toBe(16)
		expect(places.chat.top).toBe(16)
		expect(places.map.left).toBe(16)
		expect(places.map.top + places.map.height).toBe(window.height - 16)
		expect(places.video.left).toBe(16 * 2 + 320)
		expect(places.video.left + places.video.width).toBe(window.width - 16)
	})

	it("leaves the window to the call: the menus are only on the map (#2559)", () => {
		const page = readFileSync(join(SRC, "views/Ophice.vue"), "utf8")
		// hidden, not removed: the timer and its reminders keep running in a meeting
		expect(page).toMatch(/<OphiceMenus\s+v-if="me"\s+v-show="!inTiles"/)
	})

	it("swaps map and call when the map is big", () => {
		const small = meetingPlaces(window, opts)
		const big = meetingPlaces(window, { ...opts, mapBig: true })
		expect(big.map).toEqual(small.video)
		expect(big.video).toEqual(small.map)
	})

	it("opens the status menu from my chip over the cockpit", () => {
		const page = readFileSync(join(SRC, "views/Ophice.vue"), "utf8")
		const menu = page.slice(page.indexOf("<StatusMenu"), page.indexOf("</StatusMenu>"))
		expect(menu).toContain("zIndex: layer('over-cockpit', 2)")
		expect(LAYERS.find(([n]) => n === "over-cockpit")[1]).toBeGreaterThan(LAYERS.find(([n]) => n === "cockpit")[1])
	})
})
