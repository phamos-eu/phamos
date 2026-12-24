import {
	changesBetween,
	createEditor,
	DRAFT_ID,
	draftAt,
	draftItem,
	isEmptyDraft,
	newDraft,
	newKey,
	problemOf,
	questionText,
	spanOf,
	timeChanges,
	valuesOf,
	withChanges,
	withPending,
} from "./edit.js"

const entry = (values = {}) => ({
	uid: "a",
	id: "a:2026-12-24 09:00:00",
	start: "2026-12-24 09:00:00",
	end: "2026-12-24 10:00:00",
	all_day: false,
	title: "Lunch",
	location: "",
	description: "",
	private: false,
	read_only: null,
	etag: "v1",
	attendees: [],
	event: null,
	...values,
})
const itemOf = (one) => ({ entry: one, ...spanOf(one) })
const at = (day, hours = 0) => new Date(2026, 11, day, hours)

describe("values and changes", () => {
	it("send only what was changed", () => {
		const before = valuesOf(itemOf(entry()))
		expect(changesBetween(before, { ...before, title: " Lunch " })).toEqual({})
		expect(changesBetween(before, { ...before, title: "Dinner", private: true })).toEqual({ title: "Dinner", private: 1 })
		expect(changesBetween(before, { ...before, end: at(24, 11) })).toEqual({
			start: "2026-12-24 09:00:00",
			end: "2026-12-24 11:00:00",
			all_day: 0,
		})
	})

	it("count the last day of whole days, not the midnight after", () => {
		const whole = entry({ all_day: true, start_date: "2026-12-24", end_date: "2026-12-25" })
		expect(valuesOf(itemOf(whole)).end).toEqual(at(25))
		expect(timeChanges(itemOf(whole), { start: at(25), end: at(27) })).toEqual({ start: "2026-12-25", end: "2026-12-26", all_day: 1 })
		const changed = withChanges(entry(), { start: "2026-12-25", end: "2026-12-26", all_day: 1 })
		expect(spanOf(changed)).toEqual({ allDay: true, start: at(25), end: at(27) })
		expect(changed.id).toBe("a:2026-12-25 00:00:00")
	})

	it("say why they can't be saved", () => {
		const values = valuesOf(itemOf(entry()))
		expect(problemOf(values)).toBe("")
		expect(problemOf({ ...values, title: " " })).toBe("Please enter a title.")
		expect(problemOf({ ...values, end: values.start })).toBe("The end must be after the start.")
		// one without length from the phone can still get another title
		expect(problemOf({ ...values, end: values.start }, { ...values, end: values.start })).toBe("")
	})

	it("of a new appointment stay when it is moved", () => {
		const draft = newDraft({ start: at(24, 9), end: at(24, 10) }, [{ id: "ben@example.com", label: "Ben" }])
		expect(isEmptyDraft(draft)).toBe(true)
		draft.values.title = "Party"
		const later = draftAt(draft, { start: at(25), end: at(26), allDay: true })
		expect(isEmptyDraft(later)).toBe(false)
		expect(later).toMatchObject({ key: draft.key, attendees: draft.attendees, values: { title: "Party", allDay: true, end: at(25) } })
		expect(draftItem(later)).toMatchObject({ entry: { id: DRAFT_ID, title: "Party" }, start: at(25), end: at(26) })
	})

	it("get a new key each", () => {
		expect(newKey()).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
		expect(newKey()).not.toBe(newKey())
	})

	it("ask in the singular for one person", () => {
		expect(questionText("create", 1)).toBe("Send invitation to 1 person?")
		expect(questionText("change", 3)).toBe("Send update to 3 people?")
		expect(questionText("delete", 0)).toBe("Delete this appointment?")
	})
})

describe("on the way to Mailcow", () => {
	let state, server, answers, sent, told, editor, readable

	/** An editor against a server that takes the next of `answers`: a value, an error, or a promise. */
	beforeEach(() => {
		state = { draft: null, pending: [] }
		server = [entry()]
		answers = []
		sent = []
		told = []
		readable = true
		editor = createEditor(state, {
			async send(method, args) {
				sent.push([method.split(".").pop(), args])
				const answer = await answers.shift()
				if (answer instanceof Error) throw answer
				return answer
			},
			reload: async () => readable,
			find: (uid) => server.find((one) => one.uid === uid),
			show: (one) => told.push(["show", one.id]),
			follow: (from, one) => told.push(["follow", from, one?.id]),
			keep: (one, uid) => told.push(["keep", uid, one?.title]),
			changedElsewhere: () => told.push(["changed elsewhere"]),
			lost: (one) => told.push(["lost", one.title]),
		})
	})
	const shown = () => withPending(server, state.pending)
	const refusal = (values) => Object.assign(new Error(), values)
	const later = { start: "2026-12-24 12:00:00", end: "2026-12-24 13:00:00", all_day: 0 }

	it("shows a change at once and leaves the rest to the server afterwards", async () => {
		answers = [{ id: "a", error: null }]
		const done = editor.change(server[0], later)
		expect(shown()).toMatchObject([{ id: "a:2026-12-24 12:00:00", start: later.start, state: "sending" }])
		await done
		expect(sent).toEqual([
			["change_appointment", { uid: "a", start: "2026-12-24 09:00:00", etag: "v1", changes: later, notify: 0 }],
		])
		expect(state.pending).toEqual([])
	})

	it("leaves the same meeting in somebody else's calendar alone", () => {
		const theirs = entry({ id: "ben:a", read_only: "other" })
		const pending = [{ uid: "a", kind: "delete", status: "sending", entry: server[0] }]
		expect(withPending([server[0], theirs], pending)).toEqual([theirs])
	})

	it("sends nothing when nothing changed", () => {
		editor.change(server[0], {})
		expect(sent).toEqual([])
	})

	it("asks before people get mail, and sends their number", async () => {
		answers = [{ ask: 3 }, { id: "a", error: null }]
		await editor.change(server[0], later)
		expect(state.pending).toMatchObject([{ status: "asking", people: 3 }])
		expect(told.at(-1)).toEqual(["show", "a:2026-12-24 12:00:00"])
		await editor.agree(shown()[0])
		expect(sent[1][1]).toMatchObject({ notify: 3, changes: later })
		expect(state.pending).toEqual([])
	})

	it("puts everything back when the answer is no", async () => {
		answers = [{ ask: 1 }]
		await editor.change(server[0], later)
		editor.discard(shown()[0])
		expect(shown()).toEqual(server)
		expect(sent).toHaveLength(1)
	})

	it("sends a second change after the first, with the version that made", async () => {
		let finish
		answers = [new Promise((resolve) => (finish = resolve)), { id: "a", error: null }]
		const done = editor.change(server[0], later)
		editor.change(shown()[0], { title: "Dinner" })
		expect(shown()).toMatchObject([{ title: "Dinner", start: later.start }])
		expect(sent).toHaveLength(1)
		server = [entry({ ...later, all_day: false, etag: "v2" })]
		finish({ id: "a", error: null })
		await done
		expect(sent[1][1]).toMatchObject({ etag: "v2", start: later.start, changes: { title: "Dinner" } })
	})

	it("tells when a second change has nothing to go to", async () => {
		let finish
		answers = [new Promise((resolve) => (finish = resolve))]
		const done = editor.change(server[0], later)
		editor.change(shown()[0], { title: "Dinner" })
		server = []
		finish({ id: "a", error: null })
		await done
		expect(told.at(-1)).toEqual(["lost", "Dinner"])
	})

	it("keeps a failed change on screen, with the reason and another try", async () => {
		answers = [refusal({ messages: ["Mailcow did not answer"] }), { id: "a", error: null }]
		await editor.change(server[0], later)
		expect(shown()).toMatchObject([{ start: later.start, state: "failed" }])
		expect(state.pending[0].error).toBe("Mailcow did not answer")
		await editor.retry(shown()[0])
		expect(sent[1]).toEqual(sent[0])
		expect(state.pending).toEqual([])
	})

	it("sends a failed change together with the next one", async () => {
		answers = [refusal({}), { id: "a", error: null }]
		await editor.change(server[0], later)
		await editor.change(shown()[0], { title: "Dinner" })
		expect(sent[1][1]).toMatchObject({ etag: "v1", changes: { ...later, title: "Dinner" } })
	})

	it("never overwrites what was changed elsewhere", async () => {
		answers = [refusal({ exc_type: "AppointmentChanged" })]
		await editor.change(server[0], later)
		expect(told.at(-1)).toEqual(["changed elsewhere"])
		expect(shown()).toEqual(server)
	})

	it("locks a change that arrived while the calendar can't be read", async () => {
		answers = [{ id: "a", error: null }]
		readable = false
		await editor.change(server[0], { title: "Dinner" })
		expect(told).toContainEqual(["keep", "a", "Dinner"])
	})

	describe("a new appointment", () => {
		const draft = () => {
			const one = newDraft({ start: at(24, 9), end: at(24, 10) }, [{ id: "ben@example.com", label: "Ben" }])
			one.values.title = "Party"
			return one
		}

		it("is made with its people after the question", async () => {
			answers = [{ ask: 1 }, { id: "x", error: null }]
			const one = draft()
			await editor.create(one)
			expect(state.draft).toBe(null)
			await editor.agree(state.pending[0].entry)
			expect(sent[1]).toMatchObject(["create_appointment", { key: one.key, attendees: ["ben@example.com"], notify: 1, values: { title: "Party" } }])
		})

		it("goes back into the form when the answer is no", async () => {
			answers = [{ ask: 1 }]
			const one = draft()
			await editor.create(one)
			editor.discard(state.pending[0].entry)
			expect(state.draft).toMatchObject(one)
			expect(state.pending).toEqual([])
		})

		it("that failed is sent again with the same key, so it can't be made twice", async () => {
			answers = [refusal({}), refusal({}), { id: "x", error: null }]
			const one = { ...draft(), attendees: [] }
			await editor.create(one)
			expect(state.pending).toMatchObject([{ status: "failed" }])
			await editor.change(shown()[1], { title: "Big party" })
			await editor.retry(shown()[1])
			expect(sent.map(([method, args]) => [method, args.key, args.values.title])).toEqual([
				["create_appointment", one.key, "Party"],
				["create_appointment", one.key, "Big party"],
				["create_appointment", one.key, "Big party"],
			])
		})

		it("shows why Mailcow didn't take it, when ERPNext has it", async () => {
			answers = [{ id: "x", error: "503" }]
			await editor.create({ ...draft(), attendees: [] })
			expect(told.at(-1)[0]).toBe("show")
			expect(state.pending).toEqual([])
		})
	})

	describe("deleting", () => {
		it("always asks and only then takes it off the screen", async () => {
			answers = [{ deleted: true }]
			editor.remove(server[0])
			expect(state.pending).toMatchObject([{ status: "asking", people: 0 }])
			expect(sent).toEqual([])
			const done = editor.agree(server[0])
			expect(shown()).toEqual([])
			await done
			expect(sent[0]).toMatchObject(["delete_appointment", { uid: "a", etag: "v1", notify: 0 }])
		})

		it("knows the number of people beforehand", async () => {
			editor.remove(entry({ attendees: [{ email: "ben@example.com" }, { email: "kim@example.com" }] }))
			expect(state.pending[0].people).toBe(2)
		})

		it("isn't undone by the form that closes with it", async () => {
			answers = [{ deleted: true }]
			editor.remove(server[0])
			const done = editor.agree(server[0])
			editor.change(server[0], { title: "Typed before" })
			await done
			editor.change(server[0], { title: "Typed before" })
			expect(sent).toHaveLength(1)
		})

		it("a changed one that failed deletes the version the server has", async () => {
			answers = [refusal({})]
			await editor.change(server[0], later)
			editor.remove(shown()[0])
			expect(state.pending).toMatchObject([{ kind: "delete", args: { start: "2026-12-24 09:00:00", etag: "v1" } }])
		})
	})

	it("sends my Event to Mailcow again", async () => {
		server = [entry({ event: "EV1", sync_error: "503", etag: "" })]
		answers = [{ ask: 2 }, { error: null }]
		await editor.retry(server[0])
		await editor.agree(shown()[0])
		expect(sent).toEqual([
			["send_again", { event: "EV1", notify: 0 }],
			["send_again", { event: "EV1", notify: 2 }],
		])
	})
})
