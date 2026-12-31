/**
 * The Sharing panel of My Calendar (#2480): who sees my calendar and whose I see, asking and deciding.
 * The calendars beside the week (`others`) and the panel show the same person or team: what is asked
 * for in one place shows in the other at once.
 */
import { onScopeDispose, ref, watch } from "vue"
import { __ } from "../utils/i18n.js"
import { notify } from "../utils/notify.js"
import { asRequested, withShare, withoutRequest } from "./sharing.js"

const ACCESS_API = "phamos.api.calendar_access"
// SOGo may make a change it did not answer a little later; the server has settled it by then
// (SETTLE_AFTER in calendar_access.py).
const SECOND_LOOK_MS = 15 * 1000

/**
 * @param {object} options
 * @param {(method: string, args: object) => Promise} options.call  frappe-ui's `call`
 * @param {object} options.others  from `usePeopleCalendars`
 * @param {import("vue").Ref<object|null>} options.sharing  { requests: how many wait for me }, kept up to date here
 * @param {import("vue").Ref<boolean>} options.open  the panel is on screen
 */
export function useSharing({ call, others, sharing, open }) {
	const access = ref(null)
	const accessFailed = ref(false)
	const acting = ref("")
	let secondLook = null
	let changes = 0 // counts them, so a list asked for before a change doesn't undo it on screen

	async function loadAccess({ refresh = false } = {}) {
		accessFailed.value = false
		const before = changes
		try {
			const answer = await call(`${ACCESS_API}.my_access`, { refresh: refresh ? 1 : 0 })
			if (before !== changes) return
			access.value = answer
			sharing.value = { requests: access.value.requests.length }
		} catch {
			accessFailed.value = !access.value
		}
	}
	watch(open, (now) => now && loadAccess())

	/** One change at a time: `method` of the API, then `apply` its answer to what is on screen. */
	async function change(name, method, args, apply) {
		acting.value = name
		changes++
		let failed = null
		try {
			apply(await call(`${ACCESS_API}.${method}`, args))
		} catch (e) {
			failed = e
		} finally {
			changes++ // also at the end: a list may have been asked for in between
			acting.value = ""
		}
		if (!failed) return true
		const unclear = failed.exc_type === "SharingUnclear"
		notify.error(unclear ? __("Unclear whether that worked") : __("That did not work"), failed.messages?.[0] || "")
		loadAccess({ refresh: true }) // what SOGo really has now
		if (unclear) {
			clearTimeout(secondLook)
			secondLook = setTimeout(() => open.value && !acting.value && loadAccess({ refresh: true }), SECOND_LOOK_MS)
		}
		return false
	}

	function decide(request, decision) {
		return change(`${decision}:${request.name}`, "decide", { request: request.name, decision }, ({ share }) => {
			const rest = withoutRequest(access.value, request.name)
			access.value = share ? withShare(rest, request.person, share, request.calendar_name && request.calendar) : rest
			sharing.value = { requests: rest.requests.length }
		})
	}

	/** `calendar`: a team's or department's I decide about, "" for my own. */
	async function withdraw({ person }, calendar = "") {
		const name = ["withdraw", calendar, person].filter(Boolean).join(":")
		const done = await change(name, "withdraw", { person, calendar }, ({ share }) => {
			access.value = withShare(access.value, person, share, calendar)
		})
		if (!done || !calendar) return
		// it may have been my own access
		loadAccess()
		others.reload()
	}

	function shareBusyTimes(on) {
		return change("busy-times", "share_busy_times", { on: on ? 1 : 0 }, (answer) => {
			access.value = { ...access.value, ...answer }
		})
	}

	async function ask({ calendar }, { reason: why, showMine }, done) {
		const args = { calendar, reason: why, show_mine: showMine ? 1 : 0 }
		let waiting = true
		const asked = await change(`ask:${calendar}`, "ask", args, ({ requested, share }) => {
			waiting = requested
			if (!waiting) return
			others.markAsked(calendar)
			const rest = asRequested(access.value, calendar)
			access.value = share ? withShare(rest, calendar, share) : rest
		})
		// I decide about this one myself, so I see it now
		if (asked && !waiting) {
			loadAccess()
			others.reload()
		}
		if (asked) done()
	}

	/** The same from beside the week: the panel shows it too, open or not. */
	async function askFor(person) {
		let waiting
		try {
			waiting = await others.ask(person.id)
		} catch (e) {
			return notify.error(__("That did not work"), e?.messages?.[0] || "")
		}
		changes++
		if (waiting && access.value) access.value = asRequested(access.value, person.id)
		// also when the list was on its way just now: its answer doesn't count any more
		if (open.value) loadAccess()
	}

	onScopeDispose(() => clearTimeout(secondLook))

	return { access, accessFailed, acting, loadAccess, decide, withdraw, shareBusyTimes, ask, askFor }
}
