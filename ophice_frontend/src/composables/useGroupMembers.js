// "Show members" in the calendar card (#2482): the people of the team whose calendar is shown.
import { computed, ref, watch } from "vue"
import { MAX_PEOPLE } from "@spa/calendar/people.js"

/**
 * @param {object} options
 * @param {(method: string, args: object) => Promise} options.call  frappe-ui's `call`
 * @param {() => object[]} options.people  whose calendars the card was opened with; a team has `group`
 * @param {(error: Error) => void} options.onError
 */
export function useGroupMembers({ call, people, onError }) {
	const group = computed(() => people().find((person) => person.group) || null)
	const on = ref(false)
	const loading = ref(false)
	const members = ref([])
	const answer = ref({ more: false, hidden: false })

	/** Everybody shown: the team, who was clicked, then the members, as many as fit. */
	const everyone = computed(() => {
		const known = new Set(people().map((person) => person.user))
		return [...people(), ...members.value.filter((member) => !known.has(member.user))].slice(0, MAX_PEOPLE)
	})
	const more = computed(() => answer.value.more || everyone.value.length < new Set([...people(), ...members.value].map((p) => p.user)).size)

	function clear() {
		on.value = false
		members.value = []
		answer.value = { more: false, hidden: false }
	}
	watch(() => group.value?.user, clear)

	async function toggle(wanted) {
		if (!wanted) return clear()
		const calendar = group.value.user
		on.value = true
		loading.value = true
		try {
			const found = await call("phamos.api.people_calendars.get_members", { calendar })
			// another team's by now, or switched off again
			if (group.value?.user !== calendar || !on.value) return
			members.value = found.people.map((person) => ({ user: person.calendar, full_name: person.full_name, user_image: person.image }))
			answer.value = found
		} catch (error) {
			clear()
			onError(error)
		} finally {
			loading.value = false
		}
	}

	function remove(user) {
		members.value = members.value.filter((member) => member.user !== user)
	}

	return { group, on, loading, everyone, more, hidden: computed(() => answer.value.hidden), toggle, remove }
}
