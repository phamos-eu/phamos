<template>
	<!-- A space's own background image (#2433): it fills the space on the map. Owners set it. -->
	<div class="space-y-1" data-testid="space-background">
		<p class="text-xs text-ink-gray-5">{{ __("Background image") }}</p>
		<div class="flex items-center gap-2">
			<img v-if="url" :src="url" alt="" class="h-10 w-16 rounded object-cover" />
			<label class="cursor-pointer">
				<input type="file" accept="image/png,image/jpeg,image/webp,image/gif" class="hidden" data-testid="space-background-file" @change="upload" />
				<span class="inline-flex h-7 items-center rounded bg-surface-gray-2 px-2 text-sm text-ink-gray-8 hover:bg-surface-gray-3">
					{{ uploading ? __("Uploading…") : url ? __("Change image") : __("Upload image") }}
				</span>
			</label>
			<Button v-if="url" variant="ghost" size="sm" :disabled="busy" @click="remove">{{ __("Remove") }}</Button>
		</div>
		<p class="text-xs text-ink-gray-5">{{ __("Visible to everyone with the link: no photos of people.") }}</p>
		<p v-if="error" class="text-xs text-ink-red-4">{{ error }}</p>
	</div>
</template>

<script setup>
import { ref, watch } from "vue"
import { Button, call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"

const API = "phamos.api.ophice_spaces"
const props = defineProps({ space: { type: Object, required: true } })
const emit = defineEmits(["changed"])

const url = ref(props.space.background_image || "")
const busy = ref(false)
const uploading = ref(false)
const error = ref("")
watch(
	() => props.space,
	(space) => (url.value = space?.background_image || "")
)

function messageOf(data) {
	try {
		const list = JSON.parse(data?._server_messages || "[]").map((m) => JSON.parse(m).message)
		return list[list.length - 1] || data?.exception || ""
	} catch {
		return ""
	}
}

async function upload(event) {
	const file = event.target.files?.[0]
	event.target.value = ""
	if (!file) return
	busy.value = uploading.value = true
	error.value = ""
	try {
		const form = new FormData()
		form.append("space", props.space.name)
		form.append("file", file, file.name)
		const response = await fetch(`/api/method/${API}.upload_space_background`, {
			method: "POST",
			body: form,
			headers: { "X-Frappe-CSRF-Token": window.csrf_token || "" },
		})
		const data = await response.json().catch(() => ({}))
		if (!response.ok) throw new Error(messageOf(data) || __("The image could not be uploaded."))
		url.value = data.message?.url || ""
		emit("changed")
	} catch (e) {
		error.value = String(e.message || "").replace(/<[^>]*>/g, "")
	} finally {
		busy.value = uploading.value = false
	}
}

async function remove() {
	busy.value = true
	error.value = ""
	try {
		await call(`${API}.remove_space_background`, { space: props.space.name })
		url.value = ""
		emit("changed")
	} catch (e) {
		error.value = __("The background could not be removed.")
	} finally {
		busy.value = false
	}
}
</script>
