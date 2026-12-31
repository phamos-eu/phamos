import { nextTick, ref } from "vue"
import { describe, expect, it, vi } from "vitest"
import { useGroupMembers } from "./useGroupMembers.js"

const team = (user) => ({ user, full_name: user, group: true })
const person = (calendar) => ({ calendar, full_name: calendar, image: "" })
const names = (it_) => it_.everyone.value.map((p) => p.user).join(" ")

function open(shown, answer) {
	const people = ref(shown)
	const call = vi.fn(async () => answer)
	const onError = vi.fn()
	return { people, call, onError, it_: useGroupMembers({ call, people: () => people.value, onError }) }
}

describe("Show members (#2482)", () => {
	it("adds the members once each and takes them away again", async () => {
		const { it_, call } = open([team("sales"), { user: "ben" }], { people: [person("anna"), person("ben")], more: false, hidden: true })
		await it_.toggle(true)
		expect(call).toHaveBeenCalledWith("phamos.api.people_calendars.get_members", { calendar: "sales" })
		expect([names(it_), it_.more.value, it_.hidden.value]).toEqual(["sales ben anna", false, true])
		it_.remove("anna")
		expect(names(it_)).toBe("sales ben")
		await it_.toggle(false)
		expect([names(it_), it_.on.value, it_.hidden.value]).toEqual(["sales ben", false, false])
	})

	it("stops at 10 and says so", async () => {
		const many = Array.from({ length: 9 }, (_, i) => person(`p${i}`))
		const { it_ } = open([team("sales"), { user: "ben" }], { people: many, more: false, hidden: false })
		await it_.toggle(true)
		expect([it_.everyone.value.length, it_.more.value]).toEqual([10, true])
	})

	it("never shows one team's members with another team", async () => {
		let answer
		const { it_, people, call } = open([team("sales")])
		call.mockImplementation(() => new Promise((resolve) => (answer = resolve)))
		const asked = it_.toggle(true)
		people.value = [team("hr")]
		await nextTick()
		answer({ people: [person("anna")], more: false, hidden: false })
		await asked
		expect([names(it_), it_.on.value]).toEqual(["hr", false])
	})

	it("unticks itself when the server does not answer", async () => {
		const { it_, call, onError } = open([team("sales")])
		call.mockRejectedValue(new Error("down"))
		await it_.toggle(true)
		expect([it_.on.value, it_.loading.value, onError.mock.calls.length]).toEqual([false, false, 1])
	})
})
