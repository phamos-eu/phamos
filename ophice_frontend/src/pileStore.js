// How many ToDos everyone has open (#2498), for the piles in the personal spaces. Kept here, so
// that zooming out and in again does not ask the server each time.
import { reactive } from "vue"
import { call } from "frappe-ui"

/** `byUser`: {user: {late, today, week, other, boxed}}; only those the server lets me see. */
export const piles = reactive({ byUser: {}, loadedAt: 0 })

let asked = 0

/** Read the numbers, unless they are younger than `maxAge` ms. A failed read keeps the old ones. */
export async function loadPiles({ maxAge = 0 } = {}) {
	if (Date.now() - piles.loadedAt < maxAge) return
	const mine = ++asked
	try {
		const byUser = await call("phamos.api.ophice_pile.get_piles")
		if (mine === asked) Object.assign(piles, { byUser: byUser || {}, loadedAt: Date.now() })
	} catch {
		// The next round tries again.
	}
}
