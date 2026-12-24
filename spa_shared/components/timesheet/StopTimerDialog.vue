<template>
	<TimerPanel
		:model-value="modelValue"
		:options="{ title: __('Stop timer'), size: 'lg' }"
		@update:model-value="emit('update:modelValue', $event)"
	>
		<template #body-content>
			<!-- In the narrow menu a little tighter: it fits a window of 768 px without scrolling. -->
			<form v-if="session" :class="inline ? 'space-y-3' : 'space-y-4'" @submit.prevent="submit" @keydown.enter.ctrl.prevent="submit" @keydown.enter.meta.prevent="submit">
				<div class="rounded-md bg-surface-gray-2 px-3 py-2 text-sm">
					<div class="font-medium text-ink-gray-9">{{ session.project_name }}</div>
					<div class="text-ink-gray-6">{{ session.goal }}</div>
				</div>
				<FormControl
					v-model="result"
					type="textarea"
					size="sm"
					:rows="inline ? 2 : 3"
					:label="__('What did you accomplish?') + ' *'"
					:placeholder="__('Sent to the customer the next day.')"
				/>
				<WorkingModePicker v-model="workingMode" :modes="workingModes" :loaded="workingModesLoaded" />
				<div :class="inline ? 'flex flex-wrap gap-x-4 gap-y-3' : 'space-y-3'">
					<PercentInput v-model="valueAdd" :label="__('Value Add (%)')" />
					<PercentInput v-model="billable" :label="__('Percent Billable')" :buttons="false" />
				</div>
				<p class="text-xs text-ink-gray-5">{{ __(VALUE_ADD_HELP) }}</p>
				<FormControl v-model="endTime" type="datetime-local" size="sm" :label="__('End')" @input="endEdited = true" />
				<!-- Stopping never closes the ToDo by itself (#2495). -->
				<label v-if="session.todo_open" class="flex items-center gap-2 text-sm text-ink-gray-7" data-testid="stop-close-todo">
					<!-- Not FormControl: its checkbox stays white in dark mode. -->
					<input v-model="closeTodo" type="checkbox" class="rounded border-outline-gray-4" :class="{ 'bg-surface-white': !closeTodo }" />
					{{ __("Tick off the ToDo") }}
				</label>
				<ErrorMessage :message="error" />
				<div class="flex items-center justify-between gap-2">
					<span v-if="!inline" class="text-xs text-ink-gray-5">{{ __("Ctrl+Enter stops") }}</span>
					<div class="ml-auto flex gap-2">
						<Button variant="ghost" @click="emit('update:modelValue', false)">{{ __("Cancel") }}</Button>
						<Button variant="solid" type="submit" :loading="saving">{{ __("Stop and submit") }}</Button>
					</div>
				</div>
			</form>
		</template>
	</TimerPanel>
</template>

<script setup>
import { inject, onBeforeUnmount, ref, watch } from "vue"
import { call } from "frappe-ui"
import { formatForApi, parseDatetimeLocalValue, parseSystemDatetimeToUserDate, toDatetimeLocalValue } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import { billablePreset, invalidRating, VALUE_ADD_DEFAULT, VALUE_ADD_HELP } from "@spa/utils/timesheetRating.js"
import PercentInput from "./PercentInput.vue"
import { presetWorkingMode } from "@spa/utils/workingMode.js"
import spaConfig from "@/config"
import TimerPanel from "./TimerPanel.vue"
import WorkingModePicker from "./WorkingModePicker.vue"

const props = defineProps({
	modelValue: { type: Boolean, default: false },
	session: { type: Object, default: null },
})
const emit = defineEmits(["update:modelValue", "stopped", "limit"])

const API = spaConfig.api
// In a narrow card instead of a dialog (TimerPanel).
const inline = inject("timerInline", false)
const result = ref("")
const workingMode = ref("")
const workingModes = ref([])
const workingModesLoaded = ref(false)
const billable = ref(100)
const valueAdd = ref(VALUE_ADD_DEFAULT)
const endTime = ref("")
const endEdited = ref(false)
const closeTodo = ref(false)
const error = ref("")
const saving = ref(false)
let liveTimer = null

function errorText(e, fallback) {
	return e?.messages?.[0] || e?.message || fallback
}

async function open() {
	error.value = ""
	result.value = props.session?.result || ""
	workingMode.value = ""
	workingModesLoaded.value = false
	billable.value = billablePreset(props.session?.project_percent_billable)
	valueAdd.value = VALUE_ADD_DEFAULT
	endEdited.value = false
	closeTodo.value = false
	endTime.value = toDatetimeLocalValue(new Date())
	liveTimer = setInterval(() => {
		if (!endEdited.value) endTime.value = toDatetimeLocalValue(new Date())
	}, 15000)
	try {
		const options = await call(`${API}.get_timer_options`)
		workingModes.value = options.working_modes || []
		workingMode.value = presetWorkingMode(props.session?.working_mode, workingModes.value)
	} catch {
		// The picker says that no Working Mode could be loaded.
	} finally {
		workingModesLoaded.value = true
	}
}

async function submit() {
	error.value = ""
	if (!result.value.trim()) return (error.value = __("Please describe what you accomplished."))
	if (!workingMode.value) return (error.value = __("Please pick a Working Mode."))
	const ratingError = invalidRating(valueAdd.value, billable.value)
	if (ratingError) return (error.value = __(ratingError))
	const args = {
		name: props.session.name,
		result: result.value.trim(),
		working_mode: workingMode.value,
		percent_billable: billable.value,
		value_add: valueAdd.value,
		close_todo: closeTodo.value ? 1 : 0,
	}
	if (endEdited.value) {
		const end = parseDatetimeLocalValue(endTime.value)
		const segmentStart = parseSystemDatetimeToUserDate(String(props.session.open_row_from || ""))
		if (end && segmentStart && end < segmentStart) return (error.value = __("The end cannot be before the current segment started."))
		if (end) args.manual_end_time = formatForApi(end)
	}
	saving.value = true
	try {
		const response = await call(`${API}.stop_timer`, args)
		emit("update:modelValue", false)
		if (response.outcome?.exceeds) emit("limit", response)
		else emit("stopped", response)
	} catch (e) {
		error.value = errorText(e, __("Could not stop the timer"))
	} finally {
		saving.value = false
	}
}

watch(
	() => props.modelValue,
	(value) => {
		clearInterval(liveTimer)
		if (value) open()
	}
)
onBeforeUnmount(() => clearInterval(liveTimer))
</script>
