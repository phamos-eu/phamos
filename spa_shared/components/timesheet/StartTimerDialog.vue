<template>
	<TimerPanel
		ref="panel"
		:model-value="modelValue"
		:options="{ title: __('Start timer'), size: 'lg' }"
		@update:model-value="emit('update:modelValue', $event)"
	>
		<template #body-content>
			<form ref="formEl" class="space-y-4" novalidate @submit.prevent="submit" @keydown.enter.ctrl.prevent="submit" @keydown.enter.meta.prevent="submit">
				<div>
					<label class="mb-1.5 block text-xs text-ink-gray-5">{{ __("Project") }} <span class="text-ink-red-3">*</span></label>
					<div
						v-if="project"
						class="flex items-center justify-between rounded border border-outline-gray-2 bg-surface-gray-1 px-2.5 py-1.5 text-sm"
					>
						<span class="truncate text-ink-gray-9">{{ project.project_name || project.name }}</span>
						<button type="button" class="text-xs text-ink-gray-5 hover:underline" @click="clearProject">{{ __("Change") }}</button>
					</div>
					<template v-else>
						<p v-if="gitlabIssue && !gitlabIssue.project" class="mb-1.5 text-xs text-ink-amber-3" data-testid="start-no-project">
							{{ __("The GitLab Project of this issue is not linked to a Project. Please pick one.") }}
						</p>
						<FormControl v-model="search" type="text" size="sm" :placeholder="__('Search all open projects…')" @keydown.enter.exact.stop.prevent="pickFirst" />
						<div class="mt-2 max-h-56 space-y-3 overflow-y-auto">
							<div v-for="group in groups" :key="group.label">
								<div class="mb-1 text-xs font-medium uppercase tracking-wide text-ink-gray-5">{{ __(group.label) }}</div>
								<ul class="space-y-0.5">
									<li v-for="row in group.rows" :key="row.name">
										<button
											type="button"
											class="flex w-full items-center justify-between rounded px-2 py-1 text-left text-sm hover:bg-surface-gray-2"
											@click="choose(row)"
										>
											<span class="truncate text-ink-gray-9">{{ row.project_name || row.name }}</span>
											<span class="ml-2 truncate text-xs text-ink-gray-5">{{ row.customer }}</span>
										</button>
									</li>
								</ul>
							</div>
							<p v-if="!groups.length" class="text-sm text-ink-gray-5">{{ loading ? __("Loading projects…") : __("No open project found.") }}</p>
						</div>
					</template>
				</div>

				<FormControl
					v-if="project && info && info.task_rule !== 'Task is hidden'"
					v-model="task"
					type="select"
					size="sm"
					:label="info.task_rule === 'Task is mandatory' ? __('Task') + ' *' : __('Task')"
					:options="taskOptions"
				/>

				<div class="grid gap-3" :class="inline ? 'grid-cols-1' : 'grid-cols-2'">
					<FormControl v-model="minutes" type="number" size="sm" :label="__('Expected minutes')" :step="15" :min="15" />
					<FormControl v-model="startTime" type="datetime-local" size="sm" :label="__('Start')" @input="startEdited = true" />
				</div>
				<FormControl
					v-model="goal"
					type="textarea"
					size="sm"
					:label="__('Goal') + ' *'"
					:placeholder="__('What will you accomplish? Shared with the customer the next day.')"
				/>
				<!-- Filled in from my own note: say who will read it, the placeholder is not to be seen then. -->
				<p v-if="preset && goal" class="!mt-1.5 text-xs text-ink-gray-5" data-testid="goal-shared">{{ __("Shared with the customer the next day.") }}</p>
				<p v-if="gitlabIssue" class="text-xs text-ink-gray-5" data-testid="start-gitlab-issue">{{ __("Booked on GitLab issue #{0}", [gitlabIssue.issue_id]) }}</p>
				<ErrorMessage :message="error" />
				<div class="flex items-center justify-between gap-2">
					<span v-if="!inline" class="text-xs text-ink-gray-5">{{ __("Ctrl+Enter starts") }}</span>
					<div class="ml-auto flex gap-2">
						<Button variant="ghost" @click="emit('update:modelValue', false)">{{ __("Cancel") }}</Button>
						<Button variant="solid" type="submit" :loading="saving">{{ __("Start timer") }}</Button>
					</div>
				</div>
			</form>
		</template>
	</TimerPanel>
</template>

<script setup>
import { computed, inject, onBeforeUnmount, ref, watch } from "vue"
import { call } from "frappe-ui"
import { formatForApi, parseDatetimeLocalValue, toDatetimeLocalValue } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import { minutesToSeconds } from "@spa/utils/timerClock.js"
import spaConfig from "@/config"
import TimerPanel from "./TimerPanel.vue"

const props = defineProps({
	modelValue: { type: Boolean, default: false },
	/** Filled in at opening (timer.startPreset in timerStore); the user still starts it. */
	preset: { type: Object, default: null },
})
const emit = defineEmits(["update:modelValue", "started"])

const API = spaConfig.api
// In a narrow card instead of a dialog (TimerPanel).
const inline = inject("timerInline", false)
const options = ref({ my_projects: [], recent_projects: [] })
const results = ref([])
const search = ref("")
const loading = ref(false)
const project = ref(null)
const info = ref(null)
const task = ref("")
// The GitLab issue the time is booked on: { name, issue_id, project }; project: the one linked to it.
const gitlabIssue = ref(null)
// The ToDo it is started from.
const todo = ref("")
const minutes = ref(60)
const goal = ref("")
const startTime = ref(toDatetimeLocalValue(new Date()))
const startEdited = ref(false)
const error = ref("")
const saving = ref(false)
const formEl = ref(null)
const panel = ref(null)
let liveTimer = null
let searchTimer = null

const groups = computed(() => {
	if (search.value.trim().length >= 2) return results.value.length ? [{ label: "Open projects", rows: results.value }] : []
	const mine = options.value.my_projects || []
	const mineNames = new Set(mine.map((row) => row.name))
	const recent = (options.value.recent_projects || []).filter((row) => !mineNames.has(row.name))
	return [
		{ label: "My projects", rows: mine },
		{ label: "Recent", rows: recent },
	].filter((group) => group.rows.length)
})
const taskOptions = computed(() => [
	{ label: info.value?.task_rule === "Task is mandatory" ? __("Pick a task") : __("No task"), value: "" },
	...(info.value?.tasks || []).map((row) => ({ label: row.subject || row.name, value: row.name })),
])

function errorText(e, fallback) {
	return e?.messages?.[0] || e?.message || fallback
}

async function open() {
	error.value = ""
	project.value = null
	info.value = null
	task.value = ""
	gitlabIssue.value = null
	todo.value = ""
	minutes.value = 60
	goal.value = ""
	search.value = ""
	startEdited.value = false
	startTime.value = toDatetimeLocalValue(new Date())
	liveTimer = setInterval(() => {
		if (!startEdited.value) startTime.value = toDatetimeLocalValue(new Date())
	}, 15000)
	if (props.preset) fillIn(props.preset)
	loading.value = true
	try {
		options.value = await call(`${API}.get_timer_options`)
	} catch (e) {
		error.value = errorText(e, __("Could not load your projects"))
	} finally {
		loading.value = false
	}
}

async function fillIn(preset) {
	goal.value = preset.goal || ""
	todo.value = preset.todo || ""
	if (preset.minutes) minutes.value = Math.max(15, preset.minutes)
	if (preset.gitlab_issue) gitlabIssue.value = { name: preset.gitlab_issue, issue_id: preset.issue_id, project: preset.project }
	if (!preset.project) return
	await pick({ name: preset.project, project_name: preset.project_name })
	// Only a task the project offers, and only if the project was not changed meanwhile.
	if (project.value?.name === preset.project && info.value?.tasks?.some((row) => row.name === preset.task)) task.value = preset.task
}

async function pick(row) {
	project.value = row
	try {
		info.value = await call(`${API}.get_timer_project_info`, { project: row.name })
	} catch (e) {
		error.value = errorText(e, __("Could not load the project"))
	}
}

/** Picked by hand: the row that was clicked is gone, so the keyboard goes on to the next field. */
async function choose(row) {
	await pick(row)
	panel.value?.focus()
}

/** Enter in the search takes the first hit. */
function pickFirst() {
	const row = groups.value[0]?.rows[0]
	if (row) choose(row)
}

function clearProject() {
	project.value = null
	info.value = null
	task.value = ""
	panel.value?.focus()
}

async function submit() {
	error.value = ""
	const expected = minutesToSeconds(minutes.value)
	if (!project.value) return (error.value = __("Please pick a project."))
	if (info.value?.task_rule === "Task is mandatory" && !task.value) return (error.value = __("This project needs a task."))
	if (!expected) return (error.value = __("Minimum expected time is 15 minutes."))
	if (!goal.value.trim()) return (error.value = __("Please describe the goal."))
	const args = { project: project.value.name, expected_seconds: expected, goal: goal.value.trim(), task: task.value || null, gitlab_issue: gitlabIssue.value?.name || null, todo: todo.value || null }
	if (startEdited.value) {
		// The form has novalidate, so a half-typed start no longer stops the submit; it reads as "".
		if (formEl.value?.querySelector('input[type="datetime-local"]')?.validity.badInput) return (error.value = __("Please complete the start time."))
		const start = parseDatetimeLocalValue(startTime.value)
		if (start) args.manual_start_time = formatForApi(start)
	}
	saving.value = true
	try {
		const state = await call(`${API}.start_timer`, args)
		emit("started", state)
		emit("update:modelValue", false)
	} catch (e) {
		error.value = errorText(e, __("Could not start the timer"))
	} finally {
		saving.value = false
	}
}

watch(search, (value) => {
	clearTimeout(searchTimer)
	if (value.trim().length < 2) return (results.value = [])
	searchTimer = setTimeout(async () => {
		try {
			results.value = await call(`${API}.search_timer_projects`, { txt: value.trim() })
		} catch {
			results.value = []
		}
	}, 250)
})

watch(
	() => props.modelValue,
	(value) => {
		clearInterval(liveTimer)
		if (value) open()
	}
)
onBeforeUnmount(() => clearInterval(liveTimer))
</script>
