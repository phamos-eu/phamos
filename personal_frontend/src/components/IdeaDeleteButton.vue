<template>
	<button
		v-if="variant === 'link'"
		type="button"
		class="ml-auto shrink-0 text-sm text-ink-gray-6 hover:text-ink-gray-9 hover:underline disabled:opacity-50"
		:disabled="busy"
		@click.stop.prevent="remove"
	>
		{{ __("Delete Idea") }}
	</button>
	<Button v-else variant="solid" :loading="busy" @click="remove">
		<template #prefix><FeatherIcon name="trash-2" class="h-4 w-4" /></template>
		{{ __("Delete Idea") }}
	</Button>
</template>

<script setup>
import { ref } from "vue"
import { useRouter } from "vue-router"
import { toast } from "frappe-ui"

const props = defineProps({
	idea: { type: Object, required: true },
	// "" = solid button for the idea page; "link" = plain text link for the list
	variant: { type: String, default: "" },
})
const emit = defineEmits(["deleted"])
const router = useRouter()
const busy = ref(false)

async function remove() {
	if (busy.value) return
	if (!window.confirm(__("Delete this idea? It is removed for good. Ideas that came out of it stay."))) return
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
		if (!response.ok) throw new Error("delete failed")
		if (props.variant === "link") {
			emit("deleted", props.idea.name)
		} else {
			await router.push({ name: "Ideas" })
		}
	} catch (e) {
		toast.error(__("Could not delete the idea"))
	} finally {
		busy.value = false
	}
}
</script>
