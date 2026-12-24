<template>
	<!--
		Ask for more room (#2438): an owner asks map editors for a bigger size, with a reason. They get
		a ToDo and approve (the space grows in place) or decline; the owner gets a notification.
		While a request is open, this shows it instead of the form.
	-->
	<Dialog v-model="open" :options="{ title: __('Ask for more room'), size: 'sm' }">
		<template #body-content>
			<div class="space-y-3" data-testid="room-request">
				<!-- My space's own background (#2433), on the same click. -->
				<SpaceBackground v-if="space && space.space_type !== 'Office'" :space="space" />
				<SpaceProject v-if="space" :space="space" @changed="emit('changed')" />
				<p class="text-sm text-ink-gray-7">
					{{ space?.space_name }} · {{ __("now {0} × {1}", [space?.width, space?.height]) }}
				</p>
				<p v-if="pending" class="rounded-md bg-surface-gray-2 p-2 text-sm text-ink-gray-8" data-testid="room-request-pending">
					{{
						pending.mine
							? __("You asked for {0} × {1}. A map editor decides; you get a notification.", [pending.width, pending.height])
							: __("{0} asked for {1} × {2}. A map editor decides.", [pending.full_name, pending.width, pending.height])
					}}
				</p>
				<form v-else class="space-y-3" @submit.prevent="ask">
					<div class="flex items-end gap-2">
						<FormControl v-model="width" type="number" :label="__('Width')" class="w-24" :min="space?.width" data-testid="room-width" />
						<FormControl v-model="height" type="number" :label="__('Height')" class="w-24" :min="space?.height" data-testid="room-height" />
					</div>
					<FormControl v-model="reason" type="textarea" :label="__('Reason')" :maxlength="500" :placeholder="__('What do you need the room for?')" />
					<p v-if="error" class="text-sm text-ink-red-4">{{ error }}</p>
					<button type="submit" class="hidden" />
				</form>
			</div>
		</template>
		<template #actions>
			<div class="flex justify-end gap-2">
				<Button variant="ghost" @click="open = false">{{ pending ? __("Close") : __("Cancel") }}</Button>
				<Button v-if="!pending" variant="solid" :loading="busy" data-testid="room-request-send" @click="ask">
					{{ __("Ask for more room") }}
				</Button>
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { computed, ref, watch } from "vue"
import { Button, call, Dialog, FormControl } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import SpaceBackground from "./SpaceBackground.vue"
import SpaceProject from "./SpaceProject.vue"

const API = "phamos.api.ophice_space_requests"

const props = defineProps({
	/** The space to grow: { name, space_name, width, height }, or null */
	space: { type: Object, default: null },
})
const emit = defineEmits(["close", "changed"])

const open = computed({
	get: () => Boolean(props.space),
	set: (value) => !value && emit("close"),
})
const width = ref(1)
const height = ref(1)
const reason = ref("")
const pending = ref(null)
const error = ref("")
const busy = ref(false)

watch(
	() => props.space,
	async (space) => {
		if (!space) return
		width.value = space.width
		height.value = space.height
		reason.value = ""
		error.value = ""
		pending.value = null
		try {
			const found = (await call(`${API}.room_requests`, { space: space.name }))?.[0] || null
			// Another space opened meanwhile: this answer is not for it.
			if (props.space?.name === space.name) pending.value = found
		} catch {
			pending.value = null
		}
	},
	{ immediate: true }
)

async function ask() {
	busy.value = true
	error.value = ""
	try {
		await call(`${API}.ask_for_room`, { space: props.space.name, width: width.value, height: height.value, reason: reason.value })
		pending.value = { width: width.value, height: height.value, mine: true }
	} catch (e) {
		error.value = errorText(e) || __("The request could not be sent.")
	} finally {
		busy.value = false
	}
}

function errorText(e) {
	const messages = e?.messages || []
	return (messages[messages.length - 1] || e?.message || "").replace(/<[^>]*>/g, "")
}
</script>
