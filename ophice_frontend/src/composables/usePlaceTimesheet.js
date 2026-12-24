// The fitting timesheet where I stand (#2493): after a few seconds in one place the server says which
// project belongs there, and the timer's menu offers it. Walking through asks and shows nothing.
import { computed, onBeforeUnmount, ref, watch } from "vue"
import { call } from "frappe-ui"
import { parseProjects, placeOf, withProject } from "../utils/placeTimesheet.js"

/** So long I stand still before anything is offered. */
export const STAND_MS = 4000
export const PROJECTS_KEY = "phamos_ophice_area_projects"

function readProjects() {
	try {
		return parseProjects(localStorage.getItem(PROJECTS_KEY))
	} catch {
		return {} // private window
	}
}

/**
 * @param {object} options
 * @param {import("vue").Ref<object|null>} options.me  my chip, { x, y }
 * @param {import("vue").Ref<object[]>} options.areas
 * @param {import("vue").Ref<object[]>} options.spaces
 */
export function usePlaceTimesheet({ me, areas, spaces }) {
	/** { project, project_name, place } or null */
	const offer = ref(null)
	const place = computed(() => placeOf(me.value, areas.value, spaces.value))
	const key = computed(() => place.value?.key || "")
	// The place the server has answered for: once per visit is enough.
	let answered = ""
	let standing = null
	let asked = 0

	async function ask() {
		const here = place.value
		if (!here) return
		const mine = ++asked
		const last = here.remembers ? readProjects()[here.area] : null
		try {
			const found = await call("phamos.api.ophice_timesheet.project_of_place", { area: here.area, space: here.space, last: last || null })
			// I have left, or a newer question is on its way.
			if (key.value !== here.key || mine !== asked) return
			answered = here.key
			offer.value = found?.fitting ? { ...found.fitting, place: here.key } : null
		} catch {
			// It is only an offer: the next step in here asks again.
		}
	}

	// As text: my chip's status or a redrawn map is not a step.
	watch(
		() => `${key.value}|${me.value?.x}|${me.value?.y}`,
		() => {
			const now = key.value
			clearTimeout(standing)
			if (answered === now) return
			answered = ""
			offer.value = null
			if (now) standing = setTimeout(ask, STAND_MS)
		},
		{ immediate: true }
	)
	onBeforeUnmount(() => clearTimeout(standing))

	/** Someone set a project here just now, in one of the dialogs. */
	function refresh() {
		if (answered) ask()
	}

	/** I started a timer here. Which project it was stays in this browser. */
	function remember(project) {
		const here = place.value
		if (!project || !here?.remembers) return
		try {
			localStorage.setItem(PROJECTS_KEY, JSON.stringify(withProject(readProjects(), here.area, project)))
		} catch {
			return // private window
		}
		refresh()
	}

	return { offer, refresh, remember }
}
