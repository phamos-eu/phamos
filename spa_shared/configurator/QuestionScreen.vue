<template>
	<!-- One question of the configurator (#2246): choices, hosting / SLA cards, a list, a date, a
	     number, free text or a ranking. `value` in, `update` out; Enter in a one-line field continues. -->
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
				<Button size="md" :disabled="!draft.trim()" @click="addDraft">{{ __("Add") }}</Button>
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
import { computed, ref } from "vue"
import { __ } from "../utils/i18n.js"

const props = defineProps({
	screen: { type: Object, required: true },
	value: { type: [String, Number, Array], default: null },
	// hosting / SLA Items for type "items": {name, item_name, description}
	items: { type: Array, default: () => [] },
})
const emit = defineEmits(["update"])

const field = ref(null)
const draft = ref("")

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
