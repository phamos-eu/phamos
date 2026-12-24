<template>
	<!-- The Project the people of an area or a space book their time on (#2493): searched as in the timer's start form. -->
	<div class="space-y-1.5" data-testid="project-picker">
		<template v-if="modelValue">
			<span class="block text-xs text-ink-gray-5">{{ __("Timesheet project (optional)") }}</span>
			<div class="flex items-center justify-between gap-2 rounded border border-outline-gray-2 bg-surface-gray-1 px-2.5 py-1.5 text-sm">
				<span class="truncate text-ink-gray-9" data-testid="project-picked">{{ modelValue.project_name }}</span>
				<button type="button" class="flex-shrink-0 text-xs text-ink-gray-5 hover:underline" :disabled="busy" data-testid="project-remove" @click="pick(null)">{{ __("Remove") }}</button>
			</div>
		</template>
		<template v-else>
			<FormControl
				v-model="search"
				type="text"
				:label="__('Timesheet project (optional)')"
				:placeholder="__('Search all open projects…')"
				:disabled="busy"
				data-testid="project-search"
				@keydown.enter.exact.stop.prevent="rows[0] && pick(rows[0])"
			/>
			<ul v-if="rows.length" class="max-h-40 space-y-0.5 overflow-y-auto">
				<li v-for="row in rows" :key="row.name">
					<button type="button" class="flex w-full items-center justify-between rounded px-2 py-1 text-left text-sm hover:bg-surface-gray-2" data-testid="project-row" @click="pick(row)">
						<span class="truncate text-ink-gray-9">{{ row.project_name || row.name }}</span>
						<span class="ml-2 truncate text-xs text-ink-gray-5">{{ row.customer }}</span>
					</button>
				</li>
			</ul>
			<p v-else-if="searched" class="text-xs text-ink-gray-5">{{ __("No open project found.") }}</p>
		</template>
		<p v-if="error" class="text-xs text-ink-red-4">{{ error }}</p>
		<p class="text-xs text-ink-gray-5" data-testid="project-hint">{{ hint }}</p>
	</div>
</template>

<script setup>
import { onBeforeUnmount, ref, watch } from "vue"
import { call, FormControl } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"

const props = defineProps({
	/** { project, project_name } or null */
	modelValue: { type: Object, default: null },
	hint: { type: String, default: "" },
	error: { type: String, default: "" },
	busy: { type: Boolean, default: false },
})
const emit = defineEmits(["update:modelValue"])

const search = ref("")
const rows = ref([])
const searched = ref(false)
let soon = null

watch(search, (value) => {
	clearTimeout(soon)
	const wanted = value.trim()
	if (wanted.length < 2) {
		rows.value = []
		searched.value = false
		return
	}
	soon = setTimeout(async () => {
		const found = await call("phamos.api.ophice_timesheet.find_projects", { txt: wanted }).catch(() => [])
		// Typed on meanwhile: that answer comes later.
		if (search.value.trim() !== wanted) return
		rows.value = found || []
		searched.value = true
	}, 250)
})
// Once picked, the search is over. After the update: leaving the page, the browser sends the field's text once more.
watch(() => props.modelValue, () => (search.value = ""), { flush: "post" })
onBeforeUnmount(() => clearTimeout(soon))

function pick(row) {
	search.value = ""
	emit("update:modelValue", row ? { project: row.name, project_name: row.project_name || row.name } : null)
}
</script>
