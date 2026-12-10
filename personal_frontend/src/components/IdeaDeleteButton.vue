<template>
	<button
		v-if="canDelete"
		type="button"
		class="idea-delete-button"
		:disabled="busy"
		@click="onDelete"
	>
		Delete
	</button>
</template>

<script setup>
import { computed, ref } from "vue"
import { useRouter } from "vue-router"

const props = defineProps({
	idea: { type: Object, required: true },
})
const emit = defineEmits(["deleted"])

const router = useRouter()
const busy = ref(false)

function currentUser() {
	const fromFrappe = window.frappe && window.frappe.session && window.frappe.session.user
	if (fromFrappe) return fromFrappe
	const match = document.cookie.match(/(?:^|;\s*)user_id=([^;]*)/)
	return match ? decodeURIComponent(match[1]) : ""
}

// Only the creator may delete. The server checks this again.
const canDelete = computed(() => !!props.idea && props.idea.owner === currentUser())

async function onDelete() {
	if (!window.confirm("Delete this idea? This cannot be undone.")) return
	busy.value = true
	try {
		const response = await fetch("/api/method/phamos.api.idea_delete.delete_idea", {
			method: "POST",
			credentials: "include",
			headers: {
				"Content-Type": "application/json",
				"X-Frappe-CSRF-Token": window.csrf_token || "",
			},
			body: JSON.stringify({ name: props.idea.name }),
		})
		if (!response.ok) {
			let message = "The idea could not be deleted."
			try {
				const data = await response.json()
				if (data && data._server_messages) {
					const first = JSON.parse(JSON.parse(data._server_messages)[0])
					if (first && first.message) message = first.message
				}
			} catch (e) {
				// keep the default message
			}
			window.alert(message)
			return
		}
		emit("deleted", props.idea.name)
		router.push({ name: "Ideas" })
	} finally {
		busy.value = false
	}
}
</script>
