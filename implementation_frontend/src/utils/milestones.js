// Helpers of the Milestones page (#2551), kept apart from the view so they can be tested.
import dayjs from "dayjs"

/** Closed share of a milestone's issues in percent; 0 without issues. */
export function closedShare({ open = 0, closed = 0 }) {
	const all = open + closed
	return all ? Math.round((100 * closed) / all) : 0
}

/** Open and closed issues over several milestones. */
export function totals(milestones) {
	return milestones.reduce((sum, m) => ({ open: sum.open + m.open, closed: sum.closed + m.closed }), { open: 0, closed: 0 })
}

/** Past its due date and not closed yet. `today`: YYYY-MM-DD. */
export function isLate(milestone, today = dayjs().format("YYYY-MM-DD")) {
	return milestone.state !== "closed" && Boolean(milestone.due_date) && milestone.due_date < today
}

/** The sync time the page can vouch for: the oldest of its projects, null when one never synced. */
export function lastSynced(projects) {
	if (!projects.length || projects.some((p) => !p.last_synced)) return null
	return projects.map((p) => p.last_synced).sort()[0]
}
