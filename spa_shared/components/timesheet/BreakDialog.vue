<template>
	<TimerPanel
		ref="panel"
		:model-value="modelValue"
		:options="{ title: logging ? __('Track the break') : __('Track this break?'), size: logging ? 'lg' : 'md' }"
		@update:model-value="emit('update:modelValue', $event)"
	>
		<template #body-content>
			<div v-if="!logging" class="space-y-4" @keydown.enter.prevent="logging = true">
				<p class="text-sm text-ink-gray-7">
					{{ question }}
				</p>
				<p class="text-xs text-ink-gray-5">{{ __("If not, the goal and estimate of the break are dropped.") }}</p>
				<div class="flex justify-end gap-2">
					<Button variant="ghost" :loading="saving" @click="resume(false)">{{ __("No, drop it and resume") }}</Button>
					<Button variant="solid" @click="logging = true">{{ __("Yes, track it") }}</Button>
				</div>
			</div>
			<form v-else class="space-y-4" @submit.prevent="resume(true)" @keydown.enter.ctrl.prevent="resume(true)" @keydown.enter.meta.prevent="resume(true)">
				<FormControl v-model="project" type="select" size="sm" :label="__('Project') + ' *'" :options="projectOptions" />
				<!-- Same order as the Stop dialog: what was done first, then how it is booked (#2409). -->
				<FormControl v-model="goal" type="text" size="sm" :label="__('Goal') + ' *'" />
				<FormControl v-model="result" type="textarea" size="sm" :label="__('What happened?') + ' *'" />
				<WorkingModePicker v-model="workingMode" :modes="workingModes" :loaded="workingModesLoaded" />
				<div :class="inline ? 'flex flex-wrap gap-x-4 gap-y-3' : 'space-y-3'">
					<PercentInput v-model="valueAdd" :label="__('Value Add (%)')" />
					<PercentInput v-model="billable" :label="__('Percent Billable')" :buttons="false" />
				</div>
				<p class="text-xs text-ink-gray-5">{{ __(VALUE_ADD_HELP) }}</p>
				<ErrorMessage :message="error" />
				<div class="flex justify-end gap-2">
					<Button variant="ghost" @click="logging = false">{{ __("Back") }}</Button>
					<Button variant="solid" type="submit" :loading="saving">{{ __("Log break and resume") }}</Button>
				</div>
			</form>
		</template>
	</TimerPanel>
</template>

<script setup>
import { computed, inject, ref, watch } from "vue"
import { call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { formatMinutes } from "@spa/utils/timerClock.js"
import { billablePreset, invalidRating, VALUE_ADD_DEFAULT, VALUE_ADD_HELP } from "@spa/utils/timesheetRating.js"
import PercentInput from "./PercentInput.vue"
import spaConfig from "@/config"
import TimerPanel from "./TimerPanel.vue"
import WorkingModePicker from "./WorkingModePicker.vue"

const props = defineProps({
	modelValue: { type: Boolean, default: false },
	session: { type: Object, default: null },
	breakSeconds: { type: Number, default: 0 },
})
const emit = defineEmits(["update:modelValue", "resumed"])

const API = spaConfig.api
// In a narrow card instead of a dialog (TimerPanel).
const inline = inject("timerInline", false)
const panel = ref(null)
const logging = ref(false)
// The button that was pressed is gone with the question.
watch(logging, () => props.modelValue && panel.value?.focus())
const projects = ref([])
const project = ref("")
const workingMode = ref("")
const workingModes = ref([])
const workingModesLoaded = ref(false)
const billable = ref(100)
const valueAdd = ref(VALUE_ADD_DEFAULT)
const goal = ref("")
const result = ref("")
const error = ref("")
const saving = ref(false)

const breakText = computed(() => formatMinutes(props.breakSeconds))
const estimateText = computed(() => formatMinutes(props.session?.break_expected || 0))
const question = computed(() => {
	const goal = props.session?.break_goal || __("Break")
	return props.session?.break_expected
		? __("“{0}” took {1} of the {2} you estimated. Track it as its own timesheet record?", [goal, breakText.value, estimateText.value])
		: __("“{0}” took {1}. Track it as its own timesheet record?", [goal, breakText.value])
})
const projectOptions = computed(() => [
	{ label: __("Pick a project"), value: "" },
	...projects.value.map((row) => ({ label: row.project_name || row.name, value: row.name })),
])

async function open() {
	logging.value = false
	error.value = ""
	goal.value = props.session?.break_goal || ""
	result.value = ""
	valueAdd.value = VALUE_ADD_DEFAULT
	workingMode.value = ""
	workingModesLoaded.value = false
	project.value = props.session?.project || ""
	billable.value = billablePreset(props.session?.project_percent_billable)
	try {
		const options = await call(`${API}.get_timer_options`)
		const seen = new Set()
		projects.value = [
			{ name: props.session.project, project_name: props.session.project_name },
			...(options.my_projects || []),
			...(options.recent_projects || []),
		].filter((row) => row.name && !seen.has(row.name) && seen.add(row.name))
		workingModes.value = options.working_modes || []
	} catch {
		projects.value = [{ name: props.session.project, project_name: props.session.project_name }]
	} finally {
		workingModesLoaded.value = true
	}
}

async function resume(withBreak) {
	error.value = ""
	const args = { name: props.session.name }
	if (withBreak) {
		if (!project.value) return (error.value = __("Please pick a project."))
		if (!workingMode.value) return (error.value = __("Please pick a Working Mode."))
		if (!goal.value.trim() || !result.value.trim()) return (error.value = __("Please fill in the goal and what happened."))
		const ratingError = invalidRating(valueAdd.value, billable.value)
		if (ratingError) return (error.value = __(ratingError))
		Object.assign(args, {
			track_break: 1,
			break_project: project.value,
			break_goal: goal.value.trim(),
			break_result: result.value.trim(),
			break_working_mode: workingMode.value,
			break_percent_billable: billable.value,
			break_value_add: valueAdd.value,
		})
	}
	saving.value = true
	try {
		const state = await call(`${API}.resume_timer`, args)
		emit("resumed", state, withBreak)
		emit("update:modelValue", false)
	} catch (e) {
		error.value = e?.messages?.[0] || e?.message || __("Could not resume the timer")
	} finally {
		saving.value = false
	}
}

// Percent Billable follows the picked project's preset (100 when it has none).
watch(project, async (name, previous) => {
	if (!name || !previous || name === previous) return
	try {
		const info = await call(`${API}.get_timer_project_info`, { project: name })
		if (project.value === name) billable.value = billablePreset(info?.percent_billable)
	} catch {
		billable.value = billablePreset(null)
	}
})

watch(
	() => props.modelValue,
	(value) => value && open()
)
</script>
