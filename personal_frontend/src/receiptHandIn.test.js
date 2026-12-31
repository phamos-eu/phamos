import { afterEach, describe, expect, it, vi } from "vitest"
import { fileProblem, handInFile, receiptToOpen, serverMessage } from "./receiptHandIn.js"

afterEach(() => vi.unstubAllGlobals())

describe("handing in receipts (#2298)", () => {
	it("takes PDFs and photos, by type or by name", () => {
		expect(fileProblem({ name: "a.PDF", type: "", size: 1 })).toBe("")
		expect(fileProblem({ name: "photo", type: "image/jpeg", size: 1 })).toBe("")
		expect(fileProblem({ name: "a.docx", type: "", size: 1 })).not.toBe("")
	})

	it("refuses a file over the limit", () => {
		expect(fileProblem({ name: "a.pdf", type: "", size: 21 * 1024 * 1024 })).toContain("20 MB")
	})

	it("reads the server's message and survives an answer without one", () => {
		const message = JSON.stringify({ message: "The <b>PDF</b> is empty" })
		expect(serverMessage({ _server_messages: JSON.stringify([message]) })).toBe("The PDF is empty")
		expect(serverMessage({})).toBe("")
	})

	it("opens a single receipt, but not several and not while a refused file waits", () => {
		expect(receiptToOpen(["AR-1"], 0)).toBe("AR-1")
		expect(receiptToOpen(["AR-1", "AR-2"], 0)).toBe("")
		expect(receiptToOpen(["AR-1"], 1)).toBe("")
	})

	it("sends file and comment, and throws the server's reason", async () => {
		const fetch = vi.fn().mockResolvedValueOnce({ ok: true, json: async () => ({ message: { receipt: "AR-1" } }) })
		vi.stubGlobal("fetch", fetch)
		vi.stubGlobal("window", { csrf_token: "t" })
		const file = Object.assign(new Blob(["x"]), { name: "a.pdf" })
		expect(await handInFile(file, "for November")).toEqual({ receipt: "AR-1" })
		expect(fetch.mock.calls[0][1].body.get("comment")).toBe("for November")
		fetch.mockResolvedValueOnce({ ok: false, json: async () => ({}) })
		await expect(handInFile(file, "")).rejects.toThrow("Could not hand in the file")
	})
})
