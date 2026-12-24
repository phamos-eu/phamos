import { expect, it } from "vitest"
import { inOrder } from "./inOrder.js"

it("sends one after the other, also after a refused one", async () => {
	const log = []
	const waiting = []
	const send = inOrder((what) => {
		log.push(what)
		return new Promise((resolve, reject) => waiting.push({ resolve, reject }))
	})
	const note = send("note")
	const away = send("away")
	const back = send("back")
	await Promise.resolve()
	expect(log).toEqual(["note"])
	waiting[0].reject(new Error("no"))
	await expect(note).rejects.toThrow("no")
	await new Promise((resolve) => setTimeout(resolve))
	expect(log).toEqual(["note", "away"])
	waiting[1].resolve("ok")
	expect(await away).toBe("ok")
	await new Promise((resolve) => setTimeout(resolve))
	expect(log).toEqual(["note", "away", "back"])
	waiting[2].resolve()
	await back
})
