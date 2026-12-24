// The calendars of teams and departments on the map (#2482): which space has one, and where I stand.
import { spaceAt } from "./ophiceSpaces.js"

/**
 * The calendar of a space as an entry of the calendar card, or null.
 * @param {object} space  with link_doctype and link_name
 * @param {Object<string, {calendar: string, full_name: string}>} calendars  by "Team:<name>"
 */
export function calendarOf(space, calendars) {
	const found = space?.link_name && calendars?.[`${space.link_doctype}:${space.link_name}`]
	return found ? { user: found.calendar, full_name: found.full_name, user_image: "", group: true } : null
}

/**
 * Names of the spaces whose name on the map may open the menu. Under the fog of war the name lies in
 * the space's top left corner: while that is covered there is nothing to click or to reach by keyboard.
 */
export function namedSpaces(spaces, calendars, isClear) {
	return spaces.filter((space) => calendarOf(space, calendars) && isClear(space.x + 0.5, space.y + 0.5)).map((space) => space.name)
}

/** The calendar of the space a chip stands in, or null. Not of the Office, which lies under everything. */
export function calendarHere(chip, spaces, calendars, isClear) {
	if (!chip) return null
	const [x, y] = [chip.x + 0.5, chip.y + 0.5]
	if (!isClear(x, y)) return null
	return calendarOf(spaceAt(spaces.filter((space) => space.space_type !== "Office"), x, y), calendars)
}
