<template>
	<!--
		Planned and ended areas and spaces (#2439): nothing that ends is deleted. Planned ones turn up
		on their start date; ended ones can be reused with new dates, at the same spot if the land is
		free then, else at a free spot nearby.
	-->
	<Dialog v-model="open" :options="{ title: __('Planned and history'), size: 'lg' }">
		<template #body-content>
			<div class="space-y-4" data-testid="history">
				<p v-if="loading" class="text-sm text-ink-gray-5">{{ __("Loading…") }}</p>
				<p v-else-if="!planned.length && !ended.length" class="text-sm text-ink-gray-5">
					{{ __("Nothing planned and nothing ended yet. Give an area or a space a start or end date in its dialog.") }}
				</p>
				<section v-if="planned.length">
					<h3 class="mb-1 text-sm font-medium text-ink-gray-8">{{ __("Planned") }}</h3>
					<ul class="divide-y divide-outline-gray-1 text-sm">
						<li v-for="item in planned" :key="item.name" class="flex items-center gap-2 py-1.5">
							<FeatherIcon :name="item.kind === 'space' ? 'square' : 'video'" class="h-4 w-4 text-ink-gray-5" />
							<span class="flex-1 text-ink-gray-8">{{ item.title }}<span v-if="item.space_name" class="text-ink-gray-5"> · {{ item.space_name }}</span></span>
							<span class="text-ink-gray-6">{{ range(item) }}</span>
						</li>
					</ul>
				</section>
				<section v-if="ended.length">
					<h3 class="mb-1 text-sm font-medium text-ink-gray-8">{{ __("History") }}</h3>
					<ul class="divide-y divide-outline-gray-1 text-sm">
						<li v-for="item in ended" :key="item.name" class="py-1.5" data-testid="history-ended">
							<div class="flex items-center gap-2">
								<FeatherIcon :name="item.kind === 'space' ? 'square' : 'video'" class="h-4 w-4 text-ink-gray-5" />
								<span class="flex-1 text-ink-gray-8">{{ item.title }}<span v-if="item.space_name" class="text-ink-gray-5"> · {{ item.space_name }}</span></span>
								<span class="text-ink-gray-6">{{ range(item) }}</span>
								<Button v-if="reusing !== item.name" size="sm" data-testid="history-reuse" @click="startReuse(item)">{{ __("Reuse") }}</Button>
							</div>
							<div v-if="reusing === item.name" class="mt-2 flex flex-wrap items-end gap-2 rounded-md bg-surface-gray-2 p-2">
								<FormControl v-model="start" type="date" :label="__('Start date')" />
								<FormControl v-model="end" type="date" :label="__('End date')" />
								<Button v-if="!spot" variant="solid" :loading="busy" data-testid="history-reuse-confirm" @click="reuse(item)">{{ __("Reuse") }}</Button>
								<Button v-else variant="solid" :loading="busy" data-testid="history-reuse-spot" @click="reuse(item, spot)">{{ __("Reuse at the free spot nearby") }}</Button>
								<Button variant="ghost" @click="reusing = null">{{ __("Cancel") }}</Button>
								<p v-if="error" class="w-full text-sm text-ink-red-4">{{ error }}</p>
							</div>
						</li>
					</ul>
				</section>
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { computed, ref, watch } from "vue"
import { Button, call, Dialog, FeatherIcon, FormControl } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"

const API = "phamos.api.ophice_history"

const props = defineProps({
	show: { type: Boolean, default: false },
})
const emit = defineEmits(["close", "changed"])

const open = computed({
	get: () => props.show,
	set: (value) => !value && emit("close"),
})
const loading = ref(false)
const planned = ref([])
const ended = ref([])
const reusing = ref(null)
const start = ref("")
const end = ref("")
const spot = ref(null)
const error = ref("")
const busy = ref(false)

function range(item) {
	if (item.start_date && item.end_date) return `${item.start_date} – ${item.end_date}`
	if (item.start_date) return __("from {0}", [item.start_date])
	return item.end_date ? __("ended {0}", [item.end_date]) : ""
}

async function load() {
	loading.value = true
	try {
		const data = (await call(`${API}.get_history`)) || {}
		planned.value = data.planned || []
		ended.value = data.ended || []
	} catch {
		planned.value = []
		ended.value = []
	} finally {
		loading.value = false
	}
}
watch(
	() => props.show,
	(show) => show && ((reusing.value = null), load()),
	{ immediate: true }
)

function startReuse(item) {
	reusing.value = item.name
	// Today here, not in UTC (after midnight they differ).
	const now = new Date()
	start.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`
	end.value = ""
	spot.value = null
	error.value = ""
}
// Other dates: the free spot found for the old ones may not be free then.
watch([start, end], () => (spot.value = null))

async function reuse(item, at = null) {
	busy.value = true
	error.value = ""
	const args = { kind: item.kind, name: item.name, start_date: start.value || "", end_date: end.value || "" }
	try {
		await call(`${API}.reuse`, { ...args, ...(at || {}) })
		reusing.value = null
		emit("changed")
		await load()
	} catch (e) {
		error.value = errorText(e) || __("It could not be reused.")
		// The land is taken at these dates: offer the nearest free spot.
		if (!at) {
			try {
				spot.value = await call(`${API}.reuse_spot`, args)
				if (!spot.value) error.value = __("No free spot at these dates. Try other dates.")
			} catch {
				spot.value = null
			}
		}
	} finally {
		busy.value = false
	}
}

function errorText(e) {
	const messages = e?.messages || []
	return (messages[messages.length - 1] || e?.message || "").replace(/<[^>]*>/g, "")
}
</script>
