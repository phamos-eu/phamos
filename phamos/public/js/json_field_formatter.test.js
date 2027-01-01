import { afterEach, describe, expect, it, vi } from "vitest"

const Code = (value) => `<pre>${String(value).replace(/</g, "&lt;")}</pre>`

async function formatters(existing = {}) {
	vi.resetModules()
	globalThis.frappe = { provide() {}, form: { formatters: { Code, ...existing } } }
	await import("./json_field_formatter")
	return globalThis.frappe.form.formatters
}

afterEach(() => delete globalThis.frappe)

describe("the formatter for JSON fields", () => {
	it("shows the text, not HTML", async () => {
		expect((await formatters()).JSON('{"a": "<img src=x>"}')).toBe('<pre>{"a": "&lt;img src=x>"}</pre>')
	})

	it("leaves a formatter of Frappe's own alone", async () => {
		const own = () => "own"
		expect((await formatters({ JSON: own })).JSON).toBe(own)
	})
})
