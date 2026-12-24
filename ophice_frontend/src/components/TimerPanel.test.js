import { describe, expect, it } from "vitest"
import { createSSRApp, h } from "vue"
import { renderToString } from "@vue/server-renderer"
import TimerPanel from "@spa/components/timesheet/TimerPanel.vue"

const Dialog = { props: ["modelValue"], setup: (props, { slots }) => () => (props.modelValue ? h("dialog", slots["body-content"]()) : null) }

function render(inline, modelValue) {
	const app = createSSRApp({ render: () => h(TimerPanel, { modelValue, options: { title: "Stop timer" } }, { "body-content": () => "the form" }) })
	app.component("Dialog", Dialog)
	if (inline !== undefined) app.provide("timerInline", inline)
	return renderToString(app)
}

describe("where a step of the timer shows", () => {
	it("in the cockpits: a dialog, as before", async () => {
		expect(await render(undefined, true)).toContain("<dialog>")
		expect(await render(undefined, true)).toContain("the form")
		expect(await render(undefined, false)).not.toContain("the form")
	})

	it("in Ophice's timer menu: in the card, nothing on top of the map", async () => {
		const html = await render(true, true)
		expect(html).toContain("Stop timer")
		expect(html).toContain("the form")
		expect(html).not.toContain("<dialog>")
		expect(await render(true, false)).not.toContain("the form")
	})
})
