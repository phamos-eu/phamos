<template>
	<!-- Staff mode (#2248): which record the answers describe. Only for logged-in sales and implementation
	     staff; the search is Frappe's own link search, so it shows only records the user may read. -->
	<section class="flex flex-col gap-3 rounded-lg border border-outline-gray-2 bg-surface-white p-4">
		<h2 class="text-base font-semibold text-ink-gray-9">{{ __("Describe for") }}</h2>
		<div class="flex flex-wrap gap-2" role="radiogroup" :aria-label="__('Describe for')">
			<button
				v-for="option in OPTIONS"
				:key="option.value"
				type="button"
				role="radio"
				class="rounded-full border px-3 py-1 text-sm"
				:class="kind === option.value ? 'border-outline-gray-5 bg-surface-gray-7 text-ink-white' : 'border-outline-gray-2 text-ink-gray-8 hover:bg-surface-gray-2'"
				:aria-checked="kind === option.value"
				@click="choose(option.value)"
			>
				{{ option.label }}
			</button>
		</div>

		<div v-if="kind" class="flex flex-col gap-1">
			<input
				ref="field"
				v-model="text"
				type="search"
				class="form-input w-full rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
				:placeholder="__('Search {0}', [kindLabel])"
				:aria-label="__('Search {0}', [kindLabel])"
				@input="search"
				@keydown.down.prevent="move(1)"
				@keydown.up.prevent="move(-1)"
				@keydown.enter.prevent="pickActive"
			/>
			<ul v-if="results.length" class="flex flex-col rounded border border-outline-gray-2" role="listbox">
				<li v-for="(result, index) in results" :key="result.value" role="option" :aria-selected="index === active">
					<button
						type="button"
						class="flex w-full flex-col items-start px-3 py-2 text-left text-sm hover:bg-surface-gray-2"
						:class="index === active ? 'bg-surface-gray-2' : ''"
						@click="pick(result)"
					>
						<span class="text-ink-gray-9">{{ result.label || result.value }}</span>
						<span v-if="result.description || result.label" class="text-ink-gray-5">
							{{ [result.label ? result.value : "", result.description].filter(Boolean).join(" · ") }}
						</span>
					</button>
				</li>
			</ul>
			<p v-else-if="text.trim() && !searching" class="text-sm text-ink-gray-5">{{ __("Nothing found.") }}</p>
			<p v-if="error" class="text-sm text-ink-red-4" role="alert">{{ error }}</p>
		</div>

		<p class="text-sm text-ink-gray-5">
			{{ __("As a visitor, nothing is saved. For a record, your answers are saved as its Draft configuration; no mail goes out.") }}
		</p>
	</section>
</template>

<script setup>
import { computed, nextTick, ref } from "vue"
import { __ } from "../utils/i18n.js"
import { get, messageOf } from "./api.js"

const props = defineProps({
	// {doctype, name, title} or null (as a visitor)
	record: { type: Object, default: null },
})
const emit = defineEmits(["pick"])

const OPTIONS = [
	{ value: "", label: __("Nobody (as a visitor)") },
	{ value: "Implementation", label: __("Implementation") },
	{ value: "Lead", label: __("Lead") },
	{ value: "Opportunity", label: __("Opportunity") },
]

const kind = ref(props.record?.doctype || "")
const kindLabel = computed(() => OPTIONS.find((o) => o.value === kind.value)?.label || "")
const text = ref("")
const results = ref([])
const active = ref(0)
const searching = ref(false)
const error = ref("")
const field = ref(null)
let timer = null
let latest = 0

function choose(value) {
	kind.value = value
	text.value = ""
	results.value = []
	error.value = ""
	if (!value) emit("pick", null)
	else nextTick(() => field.value?.focus())
}

function search() {
	clearTimeout(timer)
	timer = setTimeout(run, 250)
}

async function run() {
	const txt = text.value.trim()
	const call = ++latest
	if (!txt) {
		results.value = []
		return
	}
	searching.value = true
	error.value = ""
	try {
		const found = await get("frappe.desk.search.search_link", { doctype: kind.value, txt, page_length: 8 })
		if (call === latest) {
			results.value = Array.isArray(found) ? found : []
			active.value = 0
		}
	} catch (e) {
		if (call === latest) error.value = messageOf(e) || __("The search did not work. Please try again.")
	} finally {
		if (call === latest) searching.value = false
	}
}

function move(step) {
	if (!results.value.length) return
	active.value = (active.value + step + results.value.length) % results.value.length
}

function pickActive() {
	const result = results.value[active.value]
	if (result) pick(result)
}

function pick(result) {
	emit("pick", { doctype: kind.value, name: result.value })
	text.value = ""
	results.value = []
}
</script>
