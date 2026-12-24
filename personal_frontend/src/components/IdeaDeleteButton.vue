<template>
	<Button
		v-if="variant !== 'link' && canDelete"
		variant="solid"
		:loading="busy"
		@click="remove(__('Delete this idea? It is removed for good. Ideas that came out of it stay.'), __('Could not delete the idea'))"
	>
		<template #prefix><FeatherIcon name="trash-2" class="h-4 w-4" /></template>
		{{ __("Delete Idea") }}
	</Button>
	<button
		v-else-if="variant === 'link'"
		type="button"
		class="shrink-0 whitespace-nowrap px-4 py-3 text-sm text-ink-gray-6 hover:text-ink-red-4 focus:outline-none focus-visible:underline"
		:disabled="busy"
		@click="remove(__('Delete this idea? It is removed for good. Ideas that came out of it stay.'), __('Could not delete the idea'))"
	>
		{{ __("Delete Idea") }}
	</button>
</template>

<script setup>
import { computed, ref, watch } from "vue"
import { useRouter } from "vue-router"

const props = defineProps({
	idea: { type: Object, required: true },
	variant: { type: String, default: "solid" },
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

// The idea page may not send the owner, so it is read from the server when it is missing.
const loadedOwner = ref("")
const ownerName = computed(() => (props.idea && props.idea.owner) || loadedOwner.value)

async function loadOwner(name, hasOwner) {
	loadedOwner.value = ""
	if (props.variant === "link" || !name || hasOwner) return
	try {
		const filters = encodeURIComponent(JSON.stringify({ name }))
		const response = await fetch(
			`/api/method/frappe.client.get_value?doctype=Idea&fieldname=owner&filters=${filters}`,
			{ credentials: "include" }
		)
		if (!response.ok) return
		const data = await response.json()
		// ignore a late answer for an idea that is no longer open
		if (!props.idea || props.idea.name !== name) return
		loadedOwner.value = (data && data.message && data.message.owner) || ""
	} catch (e) {
		// no owner, so no button
	}
}

watch(
	() => props.idea && props.idea.name,
	(name) => loadOwner(name, props.idea && props.idea.owner),
	{ immediate: true }
)

// Only the owner sees the solid button. The server checks the owner again.
const canDelete = computed(() => !!props.idea && !!ownerName.value && ownerName.value === currentUser())

async function remove(question, failMessage) {
	if (busy.value || !props.idea || !props.idea.name) return
	if (!window.confirm(question)) return
	busy.value = true
	try {
		const response = await fetch("/api/method/phamos.personal_cockpit.idea_delete.delete_idea", {
			method: "POST",
			credentials: "include",
			headers: {
				"Content-Type": "application/json",
				"X-Frappe-CSRF-Token": window.csrf_token || "",
			},
			body: JSON.stringify({ name: props.idea.name }),
		})
		if (!response.ok) {
			window.alert(failMessage)
			return
		}
		emit("deleted", props.idea.name)
		// The list stays where it is and drops the row. The idea page opens My Ideas.
		if (props.variant !== "link") router.push({ name: "Ideas" })
	} catch (e) {
		window.alert(failMessage)
	} finally {
		busy.value = false
	}
}
</script>
