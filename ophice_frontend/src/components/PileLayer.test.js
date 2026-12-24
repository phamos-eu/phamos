import { beforeEach, describe, expect, it, vi } from "vitest"
import { createSSRApp } from "vue"
import { renderToString } from "@vue/server-renderer"

const call = vi.fn()
vi.mock("frappe-ui", () => ({ call: (...args) => call(...args) }))
vi.mock("@spa/composables/useUserRealtime.js", () => ({ useUserRealtime: () => ({}) }))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i]) }))

const { loadPiles, piles } = await import("../pileStore.js")

const space = (user, more = {}) => ({ name: `s-${user}`, space_type: "Personal", owners: [{ user }], x: 2, y: 3, width: 10, height: 8, ...more })
async function render(spaces, tile = 40) {
	const { default: PileLayer } = await import("./PileLayer.vue")
	return renderToString(createSSRApp(PileLayer, { spaces, tile }))
}
const count = (html, id) => (html.match(new RegExp(`data-testid="${id}"`, "g")) || []).length

beforeEach(() => {
	call.mockReset()
	Object.assign(piles, { byUser: { anna: { late: 6, today: 9, week: 5, other: 0, boxed: 2620 }, ben: { late: 0, today: 2, week: 0, other: 0, boxed: 0 } }, loadedAt: 0 })
})

describe("the ToDo piles on the map (#2498)", () => {
	it("lies in every personal space whose numbers I get, and nowhere else", async () => {
		const html = await render([space("anna"), space("ben"), space("cara"), space("anna", { name: "team", space_type: "Team" })])
		expect(count(html, "todo-pile")).toBe(2)
		expect(html).toContain("ToDos on the pile: 6 overdue, 9 due today, 5 due this week, 0 others. Boxes with more: 4")
	})

	it("shows a sheet for each of the first 20 ToDos and the rest in boxes, but no total", async () => {
		const html = await render([space("anna")])
		expect(count(html, "pile-sheet")).toBe(20)
		expect([...html.matchAll(/ophice-pile__box--(\d+)/g)].map((m) => Number(m[1]))).toEqual([20, 100, 500, 2000])
		expect(html).not.toMatch(/2,6[24]0/)
		const few = await render([space("ben")])
		expect([count(few, "pile-sheet"), count(few, "pile-box")]).toEqual([2, 0])
	})

	it("names the piles only where there is room, and offers nothing to click", async () => {
		const near = await render([space("anna")])
		const far = await render([space("anna")], 15)
		expect(near.match(/ophice-pile__label/g)).toHaveLength(4)
		expect(far).not.toContain("ophice-pile__label")
		for (const html of [near, far]) {
			expect(html).toContain('title="Overdue"')
			expect(html).not.toMatch(/<button|tabindex/)
		}
	})

	it("asks again only when the numbers are old, and keeps them when the server fails", async () => {
		call.mockResolvedValueOnce({ ben: { late: 1, today: 0, week: 0, other: 0, boxed: 0 } })
		await loadPiles({ maxAge: 60000 })
		await loadPiles({ maxAge: 60000 })
		expect(call).toHaveBeenCalledTimes(1)
		call.mockRejectedValueOnce(new Error("offline"))
		await loadPiles()
		expect(piles.byUser.ben.late).toBe(1)
	})
})
