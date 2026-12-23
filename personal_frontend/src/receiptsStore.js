// My Accounting Receipts (#2297). The list loads once at start, so the sidebar shows the page only
// while it is switched on in Cockpit Settings and the user has an active Employee record.
import { reactive } from "vue"
import { call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import spaConfig from "./config"

export const myReceipts = reactive({ data: null, loaded: false, error: "" })

let inflight = null

export function loadMyReceipts() {
	if (!inflight) {
		inflight = call(`${spaConfig.api}.get_my_receipts`)
			.then((data) => {
				myReceipts.data = data
				myReceipts.error = ""
			})
			.catch((e) => {
				myReceipts.data = null
				myReceipts.error = e?.message || __("Could not load your receipts")
			})
			.finally(() => {
				myReceipts.loaded = true
				inflight = null
			})
	}
	return inflight
}

export function hasReceiptAccess() {
	return Boolean(myReceipts.data?.enabled && myReceipts.data?.has_employee)
}

export function receiptFileUrl(name) {
	return `/api/method/${spaConfig.api}.get_my_receipt_file?name=${encodeURIComponent(name)}`
}
