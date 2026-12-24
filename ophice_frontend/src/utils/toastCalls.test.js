import { readFileSync, readdirSync } from "node:fs"
import { join, relative } from "node:path"
import { describe, expect, it } from "vitest"

const ROOT = join(__dirname, "..", "..", "..")
const FOLDERS = ["ophice_frontend/src", "spa_shared"]

function sources(folder) {
	return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
		const path = join(folder, entry.name)
		if (entry.isDirectory()) return entry.name === "node_modules" ? [] : sources(path)
		return /\.(vue|js)$/.test(entry.name) && !entry.name.endsWith(".test.js") ? [path] : []
	})
}

describe("messages on the page", () => {
	// frappe-ui 0.1.105 only has toast(options): toast.error() throws, and nobody sees the message.
	it("go through notify, never through toast.error or toast.success", () => {
		const files = FOLDERS.flatMap((folder) => sources(join(ROOT, folder)))
		expect(files.some((file) => file.endsWith("Ophice.vue"))).toBe(true)
		expect(files.some((file) => file.endsWith("notify.js"))).toBe(true)

		const calls = files.flatMap((file) =>
			readFileSync(file, "utf8")
				.split("\n")
				.flatMap((line, i) => {
					// a comment may name them, as the one in notify.js does
					if (line.trim().startsWith("//")) return []
					return /\btoast\.(error|success)\(/.test(line) ? [`${relative(ROOT, file)}:${i + 1}`] : []
				})
		)
		expect(calls).toEqual([])
	})
})
