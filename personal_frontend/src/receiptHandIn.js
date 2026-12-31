// Handing files in to accounting (#2298): which files, and the upload of one file.
import { __ } from "@spa/utils/i18n.js"
import spaConfig from "./config"

export const RECEIPT_ACCEPT = "application/pdf,image/jpeg,image/png"
// The server checks the content (phamos/accounting/receipt_pdf.py); this only answers sooner.
export const MAX_MB = 20

/** Why this file cannot be handed in, or "" when it can. */
export function fileProblem(file) {
	const byName = /\.(pdf|jpe?g|png)$/i.test(file?.name || "")
	if (!byName && !RECEIPT_ACCEPT.split(",").includes(file?.type)) return __("Please hand in a PDF, JPG or PNG.")
	if (file.size > MAX_MB * 1024 * 1024) return __("The file is larger than {0} MB.", [MAX_MB])
	return ""
}

export function draggedFiles(event) {
	return Array.from(event?.dataTransfer?.types || []).includes("Files")
}

/** The receipt to open after handing in: the only one, and only when no refused file is left to look at. */
export function receiptToOpen(names, refused) {
	return names.length === 1 && !refused ? names[0] : ""
}

/** The message the server put in its answer, as plain text. */
export function serverMessage(json) {
	try {
		const first = JSON.parse(JSON.parse(json._server_messages)[0])
		return first.message.replace(/<[^>]+>/g, "")
	} catch (e) {
		return ""
	}
}

export async function handInFile(file, comment) {
	const body = new FormData()
	body.append("file", file, file.name)
	body.append("comment", comment)
	body.append("method", `${spaConfig.api}.hand_in_receipt`)
	const response = await fetch("/api/method/upload_file", {
		method: "POST",
		body,
		headers: { Accept: "application/json", "X-Frappe-CSRF-Token": window.csrf_token || "" },
	})
	const json = await response.json().catch(() => ({}))
	if (!response.ok) throw new Error(serverMessage(json) || __("Could not hand in the file"))
	return json.message
}
