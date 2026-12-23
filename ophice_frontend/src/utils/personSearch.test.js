import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { createSearch, moveActive, opensSearch, resultLine, resultPlace, SEARCH_MIN_CHARS, searchShortcut } from "./personSearch.js"

describe("person search (#2448)", () => {
	it("opens on Cmd+F on the Mac, on Ctrl+F elsewhere, also while typing", () => {
		expect(opensSearch({ key: "f", metaKey: true }, "MacIntel")).toBe(true)
		expect(opensSearch({ key: "F", ctrlKey: true }, "Win32")).toBe(true)
		// Ctrl+F moves the cursor in a text field on the Mac.
		expect(opensSearch({ key: "f", ctrlKey: true }, "MacIntel")).toBe(false)
		expect(opensSearch({ key: "f", metaKey: true }, "Win32")).toBe(false)
		expect(opensSearch({ key: "f", ctrlKey: true, altKey: true }, "Win32")).toBe(false)
		expect(opensSearch({ key: "f", metaKey: true, isComposing: true }, "MacIntel")).toBe(false)
		expect(opensSearch({ key: "f" })).toBe(false)
		expect(opensSearch({ key: "/" })).toBe(false)
		expect(opensSearch(null)).toBe(false)
	})

	it("shows the shortcut of the device", () => {
		expect(searchShortcut("MacIntel")).toBe("⌘F")
		expect(searchShortcut("Win32")).toBe("Ctrl+F")
		expect(searchShortcut("")).toBe("Ctrl+F")
	})

	it("moves the active row around the list", () => {
		expect(moveActive(-1, 1, 3)).toBe(0)
		expect(moveActive(-1, -1, 3)).toBe(2)
		expect(moveActive(2, 1, 3)).toBe(0)
		expect(moveActive(0, -1, 3)).toBe(2)
		expect(moveActive(0, 1, 0)).toBe(-1)
	})

	it("says Offline for someone offline and their status for someone online", () => {
		expect(resultLine({ presence: "offline", status: { kind: "away" } })).toEqual({ icon: "", label: "Offline", note: "" })
		expect(resultLine({ presence: "online", status: { kind: "brb", note: "coffee" } })).toEqual({ icon: "coffee", label: "Be right back", note: "coffee" })
		expect(resultLine({ presence: "online", status: { kind: "away" } }).label).toBe("Away")
		expect(resultLine({ presence: "online", status: null }).label).toBe("Online")
	})

	it("says where someone online stands (#2432)", () => {
		expect(resultPlace({ presence: "online", place: "Kitchen" })).toBe("Kitchen")
		expect(resultPlace({ presence: "online" })).toBe("")
		expect(resultPlace({ presence: "offline", place: "Kitchen" })).toBe("")
		expect(resultPlace(null)).toBe("")
	})

	describe("as one types", () => {
		beforeEach(() => vi.useFakeTimers())
		afterEach(() => vi.useRealTimers())

		it("waits for a pause and skips short queries", async () => {
			const fetch = vi.fn(async (q) => [{ user: q }])
			const shown = []
			const search = createSearch(fetch, (list, q) => shown.push([q, list.length]), { delay: 100 })
			search.run("o".repeat(SEARCH_MIN_CHARS - 1))
			expect(shown).toEqual([["o".repeat(SEARCH_MIN_CHARS - 1), 0]])
			search.run("ot")
			search.run("ott")
			await vi.advanceTimersByTimeAsync(100)
			expect(fetch).toHaveBeenCalledTimes(1)
			expect(fetch).toHaveBeenCalledWith("ott")
			expect(shown.at(-1)).toEqual(["ott", 1])
		})

		it("drops a slow answer to an older query", async () => {
			let release
			const fetch = vi.fn((q) => (q === "ot" ? new Promise((r) => (release = () => r([{ user: "old" }]))) : Promise.resolve([{ user: "new" }])))
			const shown = []
			const search = createSearch(fetch, (list) => shown.push(list.map((p) => p.user)), { delay: 10 })
			search.run("ot")
			await vi.advanceTimersByTimeAsync(10)
			search.run("otto")
			await vi.advanceTimersByTimeAsync(10)
			release()
			await vi.advanceTimersByTimeAsync(0)
			expect(shown).toEqual([["new"]])
		})

		it("shows nothing when the server refuses", async () => {
			const shown = []
			const search = createSearch(async () => { throw new Error("no") }, (list) => shown.push(list), { delay: 10 })
			search.run("otto")
			await vi.advanceTimersByTimeAsync(10)
			expect(shown).toEqual([[]])
		})
	})
})
