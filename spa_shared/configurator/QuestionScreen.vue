<template>
	<!-- One question of the configurator (#2246): choices, hosting / SLA cards, a list, a date, the
	     go-live dates (whole system and per module), a table of dates, a number, free text or a
	     ranking. `value` in, `update` out (per-module dates: `module-date`). -->

	<div class="flex flex-col gap-3">
		<ul v-if="screen.type === 'choice' || screen.type === 'items'" class="grid gap-2" :class="screen.type === 'items' ? 'sm:grid-cols-2' : ''">
			<li v-for="(option, index) in options" :key="option.value">
				<button
					type="button"
					class="flex h-full w-full items-start gap-3 rounded-lg border p-4 text-left"
					:class="value === option.value ? 'border-outline-gray-5 bg-surface-gray-2' : 'border-outline-gray-2 bg-surface-white hover:bg-surface-gray-1'"
					:aria-pressed="value === option.value"
					@click="pick(option.value)"
				>
					<span
						class="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border"
						:class="value === option.value ? 'border-outline-gray-5 bg-surface-gray-7 text-ink-white' : 'border-outline-gray-4'"
						aria-hidden="true"
					>
						<FeatherIcon v-if="value === option.value" name="check" class="h-3.5 w-3.5" />
					</span>
					<span class="min-w-0 flex-1">
						<span class="flex items-baseline justify-between gap-2">
							<span class="text-base font-medium text-ink-gray-9">{{ option.label }}</span>
							<kbd v-if="index < 9" class="hidden shrink-0 rounded border border-outline-gray-2 px-1 text-xs text-ink-gray-5 sm:inline">
								{{ index + 1 }}
							</kbd>
						</span>
						<span v-if="option.help" class="mt-1 block text-sm text-ink-gray-6">{{ option.help }}</span>
					</span>
				</button>
			</li>
		</ul>

		<template v-else-if="screen.type === 'list'">
			<div class="flex gap-2">
				<input
					ref="field"
					v-model="draft"
					type="text"
					maxlength="140"
					class="form-input min-w-0 flex-1 rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
					:placeholder="screen.placeholder"
					:aria-label="screen.question"
					@keydown.enter="onListEnter"
				/>
				<Button type="button" size="md" :disabled="!draft.trim()" @click="addDraft">{{ __("Add") }}</Button>
			</div>
			<ul v-if="list.length" class="flex flex-wrap gap-2">
				<li v-for="name in list" :key="name" class="flex items-center gap-1 rounded-full bg-surface-gray-2 py-1 pl-3 pr-1 text-sm text-ink-gray-8">
					{{ name }}
					<button
						type="button"
						class="flex h-6 w-6 items-center justify-center rounded-full text-ink-gray-5 hover:bg-surface-gray-3"
						:aria-label="__('Remove {0}', [name])"
						@click="removeItem(name)"
					>
						<FeatherIcon name="x" class="h-3.5 w-3.5" />
					</button>
				</li>
			</ul>
		</template>

		<input
			v-else-if="screen.type === 'date'"
			ref="field"
			type="date"
			class="form-input w-full max-w-xs rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
			:value="value"
			:aria-label="screen.question"
			@input="$emit('update', $event.target.value)"
		/>

		<template v-else-if="screen.type === 'golive'">
			<label class="flex flex-col gap-1 text-sm text-ink-gray-7">
				{{ __("The whole system") }}
				<input
					ref="field"
					type="date"
					class="form-input w-full max-w-xs rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
					:value="value"
					@input="$emit('update', $event.target.value)"
				/>
			</label>
			<template v-if="modules.length">
				<p class="mt-2 text-sm text-ink-gray-6">
					{{ __("Should a module go live at another date? Leave it empty to go live with the whole system.") }}
				</p>
				<table class="w-full text-base">
					<thead>
						<tr class="text-left text-sm text-ink-gray-5">
							<th scope="col" class="py-1 pr-3 font-normal">{{ __("Module") }}</th>
							<th scope="col" class="py-1 font-normal">{{ __("Live by") }}</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="row in modules" :key="row.module" class="border-t border-outline-gray-2">
							<th scope="row" class="py-2 pr-3 text-left font-medium text-ink-gray-8">{{ row.title }}</th>
							<td class="py-2">
								<input
									type="date"
									class="form-input w-full max-w-[12rem] rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
									:value="row.go_live_date"
									:aria-label="__('Live by: {0}', [row.title])"
									@input="$emit('module-date', row.module, $event.target.value)"
								/>
							</td>
						</tr>
					</tbody>
				</table>
			</template>
		</template>

		<template v-else-if="screen.type === 'dates'">
			<ul class="flex flex-wrap gap-2" :aria-label="__('Suggestions')">
				<li v-for="(suggestion, index) in screen.suggestions" :key="suggestion">
					<button
						type="button"
						class="flex items-center gap-1.5 rounded-full border border-outline-gray-2 bg-surface-white py-1 pl-2 pr-3 text-sm text-ink-gray-8 hover:bg-surface-gray-2"
						@click="addDate(suggestion)"
					>
						<FeatherIcon name="plus" class="h-3.5 w-3.5 text-ink-gray-5" />
						{{ suggestion }}
						<kbd v-if="index < 9" class="hidden rounded border border-outline-gray-2 px-1 text-xs text-ink-gray-5 sm:inline">{{ index + 1 }}</kbd>
					</button>
				</li>
			</ul>
			<table v-if="dateRows.length" class="w-full text-base">
				<thead>
					<tr class="text-left text-sm text-ink-gray-5">
						<th scope="col" class="w-40 py-1 pr-2 font-normal">{{ __("Date") }}</th>
						<th scope="col" class="py-1 pr-2 font-normal">{{ __("What happens") }}</th>
						<th scope="col" class="w-8 py-1"><span class="sr-only">{{ __("Remove") }}</span></th>
					</tr>
				</thead>
				<tbody>
					<tr v-for="(row, index) in dateRows" :key="index" class="border-t border-outline-gray-2 align-top">
						<td class="py-2 pr-2">
							<input
								:ref="(el) => (dateInputs[index] = el)"
								type="date"
								class="form-input w-full rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
								:value="row.date"
								:aria-label="__('Date')"
								@input="changeDate(index, 'date', $event.target.value)"
							/>
						</td>
						<td class="py-2 pr-2">
							<input
								type="text"
								maxlength="140"
								class="form-input w-full rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
								:value="row.label"
								:placeholder="__('For example: no changes in December')"
								:aria-label="__('What happens')"
								@input="changeDate(index, 'label', $event.target.value)"
							/>
						</td>
						<td class="py-2">
							<button
								type="button"
								class="flex h-7 w-7 items-center justify-center rounded text-ink-gray-5 hover:bg-surface-gray-2"
								:aria-label="__('Remove {0}', [row.label || row.date || __('Date')])"
								@click="removeDate(index)"
							>
								<FeatherIcon name="x" class="h-4 w-4" />
							</button>
						</td>
					</tr>
				</tbody>
			</table>
			<div>
				<Button type="button" size="md" @click="addDate('')">{{ __("Add a date") }}</Button>
			</div>
		</template>

		<label v-else-if="screen.type === 'number'" class="flex items-center gap-2 text-base text-ink-gray-7">
			<input
				ref="field"
				type="number"
				min="0"
				max="168"
				inputmode="numeric"
				class="form-input w-28 rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
				:value="value ?? ''"
				:aria-label="screen.question"
				@input="updateNumber($event.target.value)"
			/>
			{{ screen.unit }}
		</label>

		<textarea
			v-else-if="screen.type === 'text'"
			ref="field"
			rows="5"
			maxlength="2000"
			class="form-textarea h-auto w-full rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
			:value="value"
			:placeholder="screen.placeholder || __('Optional')"
			:aria-label="screen.question"
			@input="$emit('update', $event.target.value)"
		/>

		<template v-else-if="screen.type === 'rank'">
			<p class="text-sm text-ink-gray-6">{{ __("Tap them in order, the most important first.") }}</p>
			<ul class="grid gap-2">
				<li v-for="(option, index) in screen.options" :key="option.value">
					<button
						type="button"
						class="flex w-full items-center gap-3 rounded-lg border p-4 text-left"
						:class="rank(option.value) ? 'border-outline-gray-5 bg-surface-gray-2' : 'border-outline-gray-2 bg-surface-white hover:bg-surface-gray-1'"
						:aria-pressed="Boolean(rank(option.value))"
						@click="toggleRank(option.value)"
					>
						<span
							class="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border text-sm font-semibold"
							:class="rank(option.value) ? 'border-outline-gray-5 bg-surface-gray-7 text-ink-white' : 'border-outline-gray-4 text-ink-gray-5'"
						>
							{{ rank(option.value) || "" }}
						</span>
						<span class="flex-1 text-base font-medium text-ink-gray-9">{{ option.label }}</span>
						<kbd class="hidden rounded border border-outline-gray-2 px-1 text-xs text-ink-gray-5 sm:inline">{{ index + 1 }}</kbd>
					</button>
				</li>
			</ul>
		</template>
	</div>
</template>

<script setup>
import Button from "frappe-ui/src/components/Button/Button.vue"
import FeatherIcon from "frappe-ui/src/components/FeatherIcon.vue"
import { computed, nextTick, ref } from "vue"
import { __ } from "../utils/i18n.js"

const props = defineProps({
	screen: { type: Object, required: true },
	value: { type: [String, Number, Array], default: null },
	// (type "dates": [{date, label}])
	// hosting / SLA Items for type "items": {name, item_name, description}
	items: { type: Array, default: () => [] },
	// chosen modules for type "golive": {module, title, go_live_date}
	modules: { type: Array, default: () => [] },
})
const emit = defineEmits(["update", "module-date"])

const field = ref(null)
const draft = ref("")
const dateInputs = ref([])

// --- "dates": rows {date, label} -----------------------------------------------------------------

const dateRows = computed(() => (Array.isArray(props.value) ? props.value : []))

function addDate(label) {
	emit("update", [...dateRows.value, { date: "", label }])
	// the new row's date is what is still missing
	nextTick(() => dateInputs.value[dateRows.value.length - 1]?.focus?.())
}

function changeDate(index, key, value) {
	emit("update", dateRows.value.map((row, i) => (i === index ? { ...row, [key]: value } : row)))
}

function removeDate(index) {
	emit("update", dateRows.value.filter((_row, i) => i !== index))
}

const options = computed(() =>
	props.screen.type === "items"
		? props.items.map((item) => ({ value: item.name, label: item.item_name, help: item.description }))
		: props.screen.options || []
)
const list = computed(() => (Array.isArray(props.value) ? props.value : []))
const order = computed(() => (typeof props.value === "string" && props.value ? props.value.split(",") : []))

function pick(optionValue) {
	// Choosing the chosen option again takes it back: nothing is ever forced.
	emit("update", props.value === optionValue ? "" : optionValue)
}

function addDraft() {
	const name = draft.value.trim()
	if (name && !list.value.includes(name)) emit("update", [...list.value, name])
	draft.value = ""
}

/** Enter adds the typed name; on an empty field it continues (the form's submit). */
function onListEnter(event) {
	if (!draft.value.trim()) return
	event.preventDefault()
	addDraft()
}

function removeItem(name) {
	emit("update", list.value.filter((n) => n !== name))
}

function updateNumber(raw) {
	const number = Number.parseInt(raw, 10)
	emit("update", Number.isFinite(number) && number >= 0 ? Math.min(number, 168) : null)
}

function rank(key) {
	const index = order.value.indexOf(key)
	return index === -1 ? 0 : index + 1
}

function toggleRank(key) {
	const next = order.value.includes(key) ? order.value.filter((k) => k !== key) : [...order.value, key]
	emit("update", next.join(","))
}

/** Keys 1–9: the option at `index`, for choices, cards and the ranking. */
function choose(index) {
	if (props.screen.type === "dates") {
		const suggestion = props.screen.suggestions?.[index]
		if (suggestion) addDate(suggestion)
		return
	}
	if (props.screen.type === "rank") {
		const option = props.screen.options[index]
		if (option) toggleRank(option.value)
		return
	}
	const option = options.value[index]
	if (option) pick(option.value)
}

function focusField() {
	field.value?.focus?.()
}

defineExpose({ choose, focusField })
</script>
