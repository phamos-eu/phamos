// Where I stand, for the fitting timesheet (#2493), without Vue: the area or the open floor of a space,
// and the project I last started a timer with in an area.
import { contains } from "./ophiceShapes.js"

// Nobody works in these: everyone arrives in the start area, and Phriend stands in the other.
const NOT_MINE = ["Start", "Phriend"]
const MOST_AREAS = 50

/**
 * @returns {{key: string, area: string|null, space: string|null, remembers: boolean}|null}
 *   `remembers`: my last project here says something about this area
 */
export function placeOf(chip, areas, spaces) {
	if (!chip) return null
	const at = (row) => contains(row, chip.x + 0.5, chip.y + 0.5)
	const area = areas.find((row) => at(row))
	// Closed to me (#2442): nothing about it, nor what its space would say here.
	if (area?.closed) return null
	if (area) return { key: `area:${area.name}`, area: area.name, space: null, remembers: !NOT_MINE.includes(area.kind) }
	const space = spaces.find((row) => at(row))
	return space ? { key: `space:${space.name}`, area: null, space: space.name, remembers: false } : null
}

/** The stored {area: project}; anything broken counts as nothing. */
export function parseProjects(raw) {
	try {
		const stored = JSON.parse(raw || "{}")
		return stored && typeof stored === "object" && !Array.isArray(stored) ? stored : {}
	} catch {
		return {}
	}
}

/** The same with this one last; the areas I have not used for longest go. */
export function withProject(stored, area, project) {
	const rest = Object.entries(stored).filter(([name]) => name !== area)
	return Object.fromEntries([...rest, [area, project]].slice(-MOST_AREAS))
}
