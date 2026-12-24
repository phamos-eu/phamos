// The pricing line on the summary (#931): on the website only, not in the cockpit.
import { createSSRApp } from "vue"
import { renderToString } from "vue/server-renderer"
import SummaryView from "./SummaryView.vue"
import { emptyAnswers } from "./model.js"

const props = { answers: emptyAnswers(), catalog: {}, screens: [], stages: [] }

function render(extra) {
	return renderToString(createSSRApp(SummaryView, { ...props, ...extra }))
}

describe("SummaryView pricing link", () => {
	it("links to /pricing on the website", async () => {
		const html = await render({ homeUrl: "/" })
		expect(html).toContain('href="/pricing"')
		expect(html).toContain("Rough figures for an implementation are on our pricing page.")
	})

	it("is left out without homeUrl (cockpit)", async () => {
		expect(await render({})).not.toContain('href="/pricing"')
	})
})
