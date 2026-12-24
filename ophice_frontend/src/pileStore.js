// My ToDo pile (#2498). What is taken comes from todayStore: the "Today" menu and the pile are two
// views of the same day.
import { reactive } from "vue"
import { call } from "frappe-ui"
import { planToday, today, unplanToday } from "./todayStore.js"
import { inOrder } from "./utils/inOrder.js"

const API = "phamos.api.ophice_pile"

export const pile = reactive({
	rows: [],
	total: 0,
	closed: false,
	loaded: false,
	failed: false,
	/** The bigger boxes I opened to get here, outermost first. */
	inside: [],
	/** The open box with its ToDos, or null: {start, count, rows} */
	box: null,
	/** `start` of the box that is being read, so that my click shows at once; else null */
	opening: null,
	/** ToDos on their way: {todo: "take" | "back"} */
	saving: {},
})

// Only the answer to the newest request counts, for the pile and for the box each.
let askedPile = 0
let askedBox = 0

export async function loadPile() {
	const mine = ++askedPile
	try {
		const answer = await call(`${API}.get_pile`)
		if (mine === askedPile) Object.assign(pile, answer, { loaded: true, failed: false })
	} catch {
		if (mine === askedPile) pile.failed = true
	}
}

/** Close every box: the pile lies there again. */
export function closeBoxes() {
	closeBox()
	pile.inside = []
}

export function closeBox() {
	askedBox += 1
	pile.box = null
	pile.opening = null
}

export async function openBox({ start, count }) {
	const mine = ++askedBox
	pile.opening = start
	try {
		const answer = await call(`${API}.get_box`, { start, count })
		if (mine === askedBox) pile.box = { start, count, rows: answer.rows }
	} finally {
		if (mine === askedBox) pile.opening = null
	}
}

/** "taken", "done" or "" for a ToDo, from today's plan; what is being saved counts already. */
export function stateOf(row) {
	const saving = pile.saving[row.todo]
	if (saving) return saving === "take" ? "taken" : ""
	const item = today.items.find((entry) => entry.todo === row.todo)
	if (item) return item.done ? "done" : "taken"
	// Before the day is loaded, the pile's own answer.
	return row.taken && !today.loaded ? "taken" : ""
}

// One after the other: two changes at once would meet on the same Day Plan.
const save = inOrder((todo, back) => (back ? unplanToday(todo) : planToday(todo)))

/** Take a ToDo, or put a taken one back. */
export async function takeOrPutBack(row) {
	const state = stateOf(row)
	if (state === "done" || pile.saving[row.todo]) return
	pile.saving[row.todo] = state ? "back" : "take"
	try {
		await save(row.todo, Boolean(state))
	} finally {
		delete pile.saving[row.todo]
	}
}
