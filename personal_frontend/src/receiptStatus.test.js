import { readFileSync } from "fs"
import path from "path"
import { describe, expect, it } from "vitest"
import { receiptStatusHelp, receiptStatusTheme } from "./receiptStatus.js"

const doctype = JSON.parse(
	readFileSync(
		path.resolve(__dirname, "../../phamos/phamos/doctype/accounting_receipt/accounting_receipt.json"),
		"utf8"
	)
)
const statuses = doctype.fields.find((f) => f.fieldname === "status").options.split("\n")

describe("receipt statuses (#2297)", () => {
	it("explains every status of the doctype", () => {
		for (const status of [...statuses, "Revoked"]) expect(receiptStatusHelp(status), status).not.toBe("")
	})

	it("falls back to gray and no text for an unknown status", () => {
		expect(receiptStatusTheme("Something")).toBe("gray")
		expect(receiptStatusHelp("Something")).toBe("")
	})
})
