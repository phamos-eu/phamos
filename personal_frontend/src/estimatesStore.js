// Estimating past projects (#2571): the open round and my own results, loaded once at start for the sidebar.
import { reactive } from "vue"
import { call } from "frappe-ui"
import { errorMessage } from "@spa/utils/autosaveCore.js"
import { __ } from "@spa/utils/i18n.js"

const API = "phamos.api.personal_estimates"

export const estimates = reactive({ data: null, loaded: false, error: "" })

let inflight = null

export function loadEstimates() {
	if (!inflight) {
		inflight = call(`${API}.get_page`)
			.then((data) => {
				estimates.data = data
				estimates.error = ""
			})
			.catch((e) => {
				estimates.data = null
				estimates.error = errorMessage(e, __("The estimates could not be loaded."))
			})
			.finally(() => {
				estimates.loaded = true
				inflight = null
			})
	}
	return inflight
}

export function hasEstimates() {
	return Boolean(estimates.data?.enabled && estimates.data?.has_employee)
}

/** Save my estimate; returns my result with the real hours. */
export function saveEstimate(round, lines, toldNameIsShown) {
	return call(`${API}.save`, { round, lines, told_name_is_shown: toldNameIsShown ? 1 : 0 })
}
