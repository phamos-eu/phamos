<template>
	<!-- One part of a follow-up question set (#1787), generic for every set: a section per module or integration
	     (block), then the questions about the whole set. `values` in, `update` (key, value) out. -->
	<div class="flex flex-col gap-6">
		<section v-for="section in sections" :key="section.item || 'set'" class="flex flex-col gap-4">
			<h2 v-if="section.title" class="text-lg font-semibold text-ink-gray-9">{{ section.title }}</h2>
			<template v-for="question in section.questions" :key="answerKey(question)">
				<p v-if="question.heading && isShown(question, values)" class="text-base font-medium text-ink-gray-9">{{ question.heading }}</p>
				<fieldset v-if="isShown(question, values)" class="flex scroll-mt-24 flex-col gap-2" :data-answer-key="answerKey(question)">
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
						:step="question.type === 'number' ? (question.integer ? 1 : 'any') : undefined"
						class="form-input w-48 rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
						:value="values[answerKey(question)] || ''"
						:aria-label="question.label"
						@input="$emit('update', answerKey(question), $event.target.value)"
					/>

					<!-- rows of several cells, e.g. dates with what happens then -->
					<div v-else-if="question.type === 'table'" class="flex flex-col gap-2">
						<div v-for="(row, index) in rowsOf(question)" :key="index" class="flex flex-wrap items-end gap-2">
							<label v-for="column in question.columns" :key="column.key" class="flex min-w-0 flex-col gap-1" :class="column.type === 'text' ? 'flex-1 basis-56' : ''">
								<span class="text-sm text-ink-gray-6">{{ column.label }}<span v-if="column.required" aria-hidden="true"> *</span></span>
								<input
									:type="column.type === 'text' ? 'text' : column.type"
									class="form-input rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
									:class="column.type === 'text' ? 'w-full' : 'w-44'"
									:maxlength="column.type === 'text' ? column.max_length || 140 : undefined"
									:data-required="column.required ? '' : undefined"
									:value="row[column.key] || ''"
									@input="setCell(question, index, column.key, $event.target.value)"
								/>
							</label>
							<Button
								v-if="rowsOf(question).length > 1"
								type="button"
								variant="ghost"
								size="md"
								:aria-label="__('Remove row {0}', [index + 1])"
								@click="removeRow(question, index)"
							>
								{{ __("Remove") }}
							</Button>
						</div>
						<div v-if="rowsOf(question).length < MAX_TABLE_ROWS">
							<Button type="button" variant="subtle" size="sm" @click="addRow(question)">{{ question.add_label || __("Add a row") }}</Button>
						</div>
					</div>

					<div v-else-if="question.type === 'reference'" class="flex flex-col gap-3">
						<!-- the customer reference to read: opens in a new tab, so the answers stay on this page -->
						<a
							v-if="question.reference"
							:href="question.reference.url"
							target="_blank"
							rel="noopener"
							class="flex flex-col gap-1 rounded border border-outline-gray-2 bg-surface-gray-1 p-4 hover:border-outline-gray-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-outline-gray-5"
						>
							<span class="text-lg font-semibold text-ink-gray-9">{{ question.reference.title }}</span>
							<span v-if="question.reference.subtitle" class="text-base text-ink-gray-7">{{ question.reference.subtitle }}</span>
							<span v-if="referenceFacts(question.reference)" class="text-sm text-ink-gray-6">{{ referenceFacts(question.reference) }}</span>
							<span class="text-base text-ink-blue-3 underline">{{ __("Read the reference") }} · {{ aboutMinutes(3, __) }}</span>
						</a>
						<div class="flex flex-wrap gap-2">
						<button
							v-for="option in question.options"
							:key="option.value"
							type="button"
							class="rounded border px-3 py-1.5 text-base"
							:class="values[answerKey(question)] === option.value ? 'border-outline-gray-5 bg-surface-gray-2' : 'border-outline-gray-2 bg-surface-white'"
							@click="$emit('update', answerKey(question), option.value)"
						>
							{{ option.label }}
						</button>
						</div>
					</div>

					<!-- a total that its parts must add up to: said while typing, checked again on Finish -->
					<p v-if="question.sum_of && sumMismatch(question, values)" class="text-sm text-ink-amber-3" role="status">
						{{ sumMismatch(question, values) }}
					</p>
				</fieldset>
			</template>
		</section>
	</div>
</template>

<script setup>
import { __ } from "../utils/i18n.js"
import Button from "frappe-ui/src/components/Button/Button.vue"
import { aboutMinutes, answerKey, isShown, sumMismatch } from "./followupModel.js"

const MAX_TABLE_ROWS = 10 // as the server (followups.MAX_TABLE_ROWS)

const props = defineProps({
	/** [{item, title, questions}] as the server sends them (engine.get_followup). */
	sections: { type: Array, required: true },
	/** Answers by key ("question" or "question|item"). */
	values: { type: Object, required: true },
})
const emit = defineEmits(["update"])

/** "Manufacturing · Accounting, Inventory": the reference's industry and modules in one line. */
function referenceFacts(reference) {
	const modules = (reference.modules || []).map((module) => module[1]).join(", ")
	return [reference.industry, modules].filter(Boolean).join(" · ")
}

function optionsOf(question) {
	if (question.type === "yesno") return [{ value: "Yes", label: __("Yes") }, { value: "No", label: __("No") }]
	return question.options || []
}

/** The table's rows; one empty row to start with. */
function rowsOf(question) {
	const rows = props.values[answerKey(question)]
	return Array.isArray(rows) && rows.length ? rows : [{}]
}

function setCell(question, index, key, value) {
	const rows = rowsOf(question).map((row) => ({ ...row }))
	rows[index][key] = value
	emit("update", answerKey(question), rows)
}

function addRow(question) {
	emit("update", answerKey(question), [...rowsOf(question).map((row) => ({ ...row })), {}])
}

function removeRow(question, index) {
	emit("update", answerKey(question), rowsOf(question).filter((row, i) => i !== index))
}

function toggle(question, value, on) {
	const key = answerKey(question)
	const current = new Set(props.values[key] || [])
	if (on) current.add(value)
	else current.delete(value)
	emit("update", key, [...current])
}
</script>
