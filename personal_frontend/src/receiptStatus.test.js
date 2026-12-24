import { readFileSync } from "fs"
import path from "path"
import { describe, expect, it } from "vitest"
import { receiptStatusHelp, receiptStatusTheme } from "./receiptStatus.js"

// The statuses of the accounting board: on version-15 the field itself has no options.
const api = readFileSync(path.resolve(__dirname, "../../phamos/api/accounting_spa.py"), "utf8")
const board = api.match(/RECEIPT_KANBAN_STATUSES = \(([^)]*)\)/)[1]
const statuses = [...board.matchAll(/"([^"]+)"/g)].map((match) => match[1])

describe("receipt statuses (#2297)", () => {
	it("explains every status accounting uses", () => {
		expect(statuses).toContain("Sent to DATEV")
		for (const status of [...statuses, "Cancelled", "Revoked"]) expect(receiptStatusHelp(status), status).not.toBe("")
	})

	it("falls back to gray and no text for an unknown status", () => {
		expect(receiptStatusTheme("Something")).toBe("gray")
		expect(receiptStatusHelp("Something")).toBe("")
	})
})
