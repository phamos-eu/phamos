<template>
	<!-- One part of a follow-up question set (#1787), generic for every set: a section per module or integration
	     (block), then the questions about the whole set. `values` in, `update` (key, value) out. -->
	<div class="flex flex-col gap-6">
		<section v-for="section in sections" :key="section.item || 'set'" class="flex flex-col gap-4">
			<h2 v-if="section.title" class="text-lg font-semibold text-ink-gray-9">{{ section.title }}</h2>
			<template v-for="question in section.questions" :key="answerKey(question)">
				<p v-if="question.heading && isShown(question, values)" class="text-base font-medium text-ink-gray-9">{{ question.heading }}</p>
				<fieldset v-if="isShown(question, values)" class="flex flex-col gap-2">
					<legend class="mb-1 text-base font-medium text-ink-gray-9">
						{{ question.label }}<span v-if="question.required" class="text-ink-gray-5" aria-hidden="true"> *</span>
					</legend>
					<p v-if="question.help" class="text-sm text-ink-gray-6">{{ question.help }}</p>

					<!-- one choice, a set to start with, yes / no -->
					<div v-if="['single', 'set_choice', 'yesno'].includes(question.type)" class="grid gap-2" :class="question.type === 'set_choice' ? 'sm:grid-cols-2' : ''">
						<label
							v-for="option in optionsOf(question)"
							:key="option.value"
							class="flex cursor-pointer items-start gap-3 rounded-lg border p-3"
							:class="values[answerKey(question)] === option.value ? 'border-outline-gray-5 bg-surface-gray-2' : 'border-outline-gray-2 bg-surface-white hover:bg-surface-gray-1'"
						>
							<input
								type="radio"
								class="mt-1"
								:name="answerKey(question)"
								:value="option.value"
								:checked="values[answerKey(question)] === option.value"
								@change="$emit('update', answerKey(question), option.value)"
							/>
							<span class="min-w-0 flex-1">
								<span class="block text-base text-ink-gray-9">{{ option.label }}</span>
								<span v-if="option.help" class="mt-0.5 block text-sm text-ink-gray-6">{{ option.help }}</span>
								<span v-if="option.minutes" class="mt-0.5 block text-sm text-ink-gray-5">{{ aboutMinutes(option.minutes, __) }}</span>
							</span>
						</label>
					</div>

					<!-- several choices -->
					<div v-else-if="question.type === 'multi'" class="grid gap-2">
						<label
							v-for="option in question.options"
							:key="option.value"
							class="flex cursor-pointer items-start gap-3 rounded-lg border border-outline-gray-2 bg-surface-white p-3 hover:bg-surface-gray-1"
						>
							<input
								type="checkbox"
								class="mt-1"
								:checked="(values[answerKey(question)] || []).includes(option.value)"
								@change="toggle(question, option.value, $event.target.checked)"
							/>
							<span class="text-base text-ink-gray-9">{{ option.label }}</span>
						</label>
					</div>

					<!-- 1 to 5 -->
					<div v-else-if="question.type === 'scale'" class="flex flex-wrap gap-2" role="radiogroup" :aria-label="question.label">
						<button
							v-for="n in 5"
							:key="n"
							type="button"
							role="radio"
							class="h-10 w-10 rounded border text-base"
							:class="values[answerKey(question)] === String(n) ? 'border-outline-gray-5 bg-surface-gray-7 text-ink-white' : 'border-outline-gray-2 bg-surface-white text-ink-gray-8 hover:bg-surface-gray-1'"
							:aria-checked="values[answerKey(question)] === String(n)"
							@click="$emit('update', answerKey(question), String(n))"
						>
							{{ n }}
						</button>
					</div>

					<textarea
						v-else-if="question.type === 'text'"
						class="form-textarea min-h-[5rem] rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
						:maxlength="question.max_length || 2000"
						:value="values[answerKey(question)] || ''"
						:aria-label="question.label"
						@input="$emit('update', answerKey(question), $event.target.value)"
					/>

					<input
						v-else-if="question.type === 'number' || question.type === 'date'"
						:type="question.type"
						:min="question.type === 'number' && question.min != null ? question.min : undefined"
						class="form-input w-48 rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
						:value="values[answerKey(question)] || ''"
						:aria-label="question.label"
						@input="$emit('update', answerKey(question), $event.target.value)"
					/>

					<div v-else-if="question.type === 'reference'" class="flex flex-wrap gap-2">
						<button
							v-for="option in referenceOptions"
							:key="option.value"
							type="button"
							class="rounded border px-3 py-1.5 text-base"
							:class="values[answerKey(question)] === option.value ? 'border-outline-gray-5 bg-surface-gray-2' : 'border-outline-gray-2 bg-surface-white'"
							@click="$emit('update', answerKey(question), option.value)"
						>
							{{ option.label }}
						</button>
					</div>
				</fieldset>
			</template>
		</section>
	</div>
</template>

<script setup>
import { __ } from "../utils/i18n.js"
import { aboutMinutes, answerKey, isShown } from "./followupModel.js"

const props = defineProps({
	/** [{item, title, questions}] as the server sends them (engine.get_followup). */
	sections: { type: Array, required: true },
	/** Answers by key ("question" or "question|item"). */
	values: { type: Object, required: true },
})
const emit = defineEmits(["update"])

const referenceOptions = [
	{ value: "read", label: __("I have read it") },
	{ value: "skipped", label: __("Not for me") },
]

function optionsOf(question) {
	if (question.type === "yesno") return [{ value: "Yes", label: __("Yes") }, { value: "No", label: __("No") }]
	return question.options || []
}

function toggle(question, value, on) {
	const key = answerKey(question)
	const current = new Set(props.values[key] || [])
	if (on) current.add(value)
	else current.delete(value)
	emit("update", key, [...current])
}
</script>
