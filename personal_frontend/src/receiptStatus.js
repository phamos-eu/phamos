// Statuses of an Accounting Receipt (#2297): the names accounting works with, each with one line
// that says what it means for the person who handed the receipt in.
import { __ } from "@spa/utils/i18n.js"

// Same colours as the accounting statistics (phamos/api/accounting_stats.py).
const THEMES = {
	Inbox: "gray",
	"Needs Decision": "orange",
	"Approved to Pay": "blue",
	"Do Not Pay": "red",
	"Sent to DATEV": "blue",
	Paid: "green",
	Cancelled: "gray",
	Revoked: "gray",
}

export function receiptStatusTheme(status) {
	return THEMES[status] || "gray"
}

export function receiptStatusHelp(status) {
	switch (status) {
		case "Inbox":
			return __("Accounting has the receipt and has not started on it yet.")
		case "Needs Decision":
			return __("The receipt has been read; accounting decides what happens next.")
		case "Approved to Pay":
			return __("Accounting approved the receipt; the payment follows.")
		case "Do Not Pay":
			return __("Accounting will not pay this receipt.")
		case "Sent to DATEV":
			return __("The receipt went to the tax advisor for booking.")
		case "Paid":
			return __("The receipt is paid.")
		case "Cancelled":
			return __("Accounting cancelled this receipt; nothing more happens with it.")
		case "Revoked":
			return __("You took this receipt back; accounting does not work on it.")
		default:
			return ""
	}
}
