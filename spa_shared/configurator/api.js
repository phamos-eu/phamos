// Calls of the configurator page (#2247, #2248). Plain fetch keeps the guest page free of the whole frappe-ui
// bundle; the server's frappe.throw texts come back on the error as `messages`.
import { __ } from "../utils/i18n.js"

async function call(method, { args = {}, httpMethod = "POST" } = {}) {
	const get = httpMethod === "GET"
	const query = get ? `?${new URLSearchParams(args)}` : ""
	const response = await fetch(`/api/method/${method}${query}`, {
		method: httpMethod,
		credentials: "same-origin",
		headers: {
			Accept: "application/json",
			...(get ? {} : { "Content-Type": "application/json" }),
			"X-Frappe-CSRF-Token": window.csrf_token || "",
		},
		body: get ? undefined : JSON.stringify(args),
	})
	const data = await response.json().catch(() => ({}))
	if (!response.ok) {
		let messages = []
		try {
			messages = JSON.parse(data._server_messages || "[]").map((m) => JSON.parse(m).message)
		} catch {
			messages = []
		}
		const error = new Error(String(response.status))
		error.messages = response.status === 429 ? [__("Too many requests. Please wait a moment and try again.")] : messages
		throw error
	}
	return data.message
}

/** POST to a whitelisted method. */
export function post(method, args) {
	return call(method, { args, httpMethod: "POST" })
}

/** GET a whitelisted method; `args` become the query string. */
export function get(method, args) {
	return call(method, { args, httpMethod: "GET" })
}

/** The first server message of a failed call, as plain text, or "". */
export function messageOf(e) {
	const messages = e?.messages
	if (Array.isArray(messages) && messages.length) return String(messages[0]).replace(/<[^>]*>/g, "")
	return ""
}
