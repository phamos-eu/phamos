// Deciding on a plan change (#2242): the Decisions page and the Roadmap's chapter panel (#2243)
// share it. A decision that needs or may take a reason opens DecisionDialog first; the server
// checks every decision again (implementation_change.py).
import { reactive, ref } from "vue"
import { call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { notifySuccess } from "@spa/utils/notify.js"
import { ACTIONS, CHANGE_API, doneMessage, reasonFor, targetName } from "../utils/decisions.js"

const DIALOG_TEXT = {
	reject: () => ({ title: __("Reject the proposal"), confirm: __("Reject") }),
	withdraw: () => ({ title: __("Withdraw your proposal"), confirm: __("Withdraw") }),
	dispute: () => ({ title: __("Dispute the change"), confirm: __("Dispute") }),
}

/**
 * `onDone()` runs after every attempt, so the caller reloads what it shows; `onError(message)`
 * shows a failure that happened outside the dialog.
 */
export function useDecision({ onDone, onError } = {}) {
	// the change whose decision is on its way, so its buttons wait, and which button spins
	const busy = ref(null)
	const busyAction = ref(null)
	const dialog = reactive({ open: false, title: "", confirm: "", target: "", reason: "", required: false, error: "", change: null, action: null })

	function act(change, action) {
		if (!ACTIONS[action] || busy.value) return
		if (!reasonFor(action)) return send(change, action)
		Object.assign(dialog, {
			...DIALOG_TEXT[action](),
			open: true,
			target: `${__(change.change_type)} · ${targetName(change)}`,
			reason: "",
			required: reasonFor(action) === "required",
			error: "",
			change,
			action,
		})
	}

	function submitDialog() {
		if (dialog.required && !dialog.reason.trim()) {
			dialog.error = __("Give a short reason.")
			return
		}
		send(dialog.change, dialog.action, dialog.reason.trim())
	}

	async function send(change, action, reason) {
		busy.value = change.name
		busyAction.value = action
		try {
			const status = await call(`${CHANGE_API}.${ACTIONS[action].method}`, { name: change.name, ...(reason !== undefined ? { reason } : {}) })
			dialog.open = false
			notifySuccess(doneMessage(action, status, __))
		} catch (e) {
			const message = e?.messages?.[0] || e?.message || __("Could not save the decision")
			if (dialog.open) dialog.error = message
			else onError?.(message)
		} finally {
			busy.value = null
			busyAction.value = null
			await onDone?.()
		}
	}

	return { busy, busyAction, dialog, act, submitDialog }
}
