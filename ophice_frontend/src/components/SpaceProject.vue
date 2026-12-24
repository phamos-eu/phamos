<template>
	<!-- The timesheet project of a space (#2493), stored at once like its background. Its owners and map editors set it. -->
	<ProjectPicker v-if="known" :model-value="project" :hint="hint" :error="error" :busy="busy" @update:model-value="store" />
</template>

<script setup>
import { computed, ref, watch } from "vue"
import { call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import ProjectPicker from "./ProjectPicker.vue"

const API = "phamos.api.ophice_timesheet"
const props = defineProps({ space: { type: Object, required: true } })
const emit = defineEmits(["changed"])

const project = ref(null)
// The Implementation's project, used while none is set.
const other = ref(null)
// False without an answer: someone who may not see project names gets no field either.
const known = ref(false)
const busy = ref(false)
const error = ref("")
const hint = computed(() =>
	!project.value && other.value
		? __("Now it is {0}, the Implementation's project.", [other.value.project_name])
		: __("Offered in the Timer menu to whoever stands in this space. An area can have its own.")
)

watch(
	() => props.space.name,
	() => {
		known.value = false
		error.value = ""
		load()
	},
	{ immediate: true }
)

async function load() {
	const asked = props.space.name
	const found = await call(`${API}.project_of_place`, { space: asked }).catch(() => null)
	// Another space opened meanwhile: this answer is not for it.
	if (props.space.name !== asked) return
	known.value = Boolean(found)
	project.value = found?.own || null
	other.value = found?.own ? null : found?.fitting || null
}

async function store(next) {
	busy.value = true
	error.value = ""
	try {
		await call(`${API}.set_space_project`, { space: props.space.name, project: next?.project || "" })
		await load()
		emit("changed")
	} catch (e) {
		error.value = e?.messages?.[0] || e?.message || __("Could not be saved.")
	} finally {
		busy.value = false
	}
}
</script>
