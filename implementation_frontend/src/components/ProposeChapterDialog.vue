<template>
	<!-- Propose new dates or a new target level for one agreed chapter (#2243, #2219 decision 1).
	     What the new dates do shows before sending (preview_chapter_dates, decision 11); nothing
	     is blocked for it. Both sides propose; the other side decides on the Roadmap or on the
	     Decisions page. A type with an open proposal is read-only here (decision 7). -->
	<Dialog
		:model-value="modelValue"
		:options="{
			title: __('Propose a change to {0}', [bar.title || bar.name]),
			size: 'lg',
			actions: [
				{ label: __('Cancel'), variant: 'subtle', onClick: close },
				{ label: __('Propose'), variant: 'solid', loading: saving, disabled: !toSend.length, onClick: submit },
			],
		}"
		@update:model-value="emit('update:modelValue', $event)"
	>
		<template #body-content>
			<div class="flex flex-col gap-3">
				<div class="grid grid-cols-2 gap-3">
					<FormControl v-model="form.planned_start" type="date" :label="__('Planned start')" :disabled="Boolean(openDates)" />
					<FormControl v-model="form.target_date" type="date" :label="__('Target date')" :disabled="Boolean(openDates)" />
				</div>
				<p v-if="openDates" class="text-xs text-ink-gray-5">{{ __("A date proposal is open; decide on it first.") }}</p>

				<FormControl
					v-model="form.target_level"
					type="select"
					:label="__('Target level')"
					:options="levelOptions"
					:disabled="Boolean(openLevel)"
				/>
				<p v-if="openLevel" class="text-xs text-ink-gray-5">{{ __("A target level proposal is open; decide on it first.") }}</p>

				<div v-if="preview || previewError" class="rounded-lg bg-surface-gray-2 px-3 py-2 text-sm" aria-live="polite">
					<p v-if="previewError" class="text-ink-red-4">{{ previewError }}</p>
					<template v-else>
						<p :class="preview.end_shift_days > 0 ? 'text-ink-amber-3' : 'text-ink-gray-8'">
							{{ preview.end_shift_days ? __("End date {0}", [shiftLabel(preview.end_shift_days, __)]) : __("End date unchanged") }}
						</p>
						<p v-for="clash in preview.clashes" :key="clash.chapter" class="text-ink-red-4">
							{{ clash.direction === "depends on" ? __("Overlaps {0}, which it waits for", [clash.title]) : __("Overlaps {0}, which waits for it", [clash.title]) }}
						</p>
					</template>
				</div>

				<FormControl v-model="form.reason" type="textarea" :label="__('Reason')" :rows="3" />
				<ErrorMessage :message="error" />
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from "vue"
import { call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { notifySuccess } from "@spa/utils/notify.js"
import spaConfig from "../config"
import { CHANGE_API, shiftLabel } from "../utils/decisions.js"
import { openProposal, proposalsToSend } from "../utils/roadmapView.js"

const props = defineProps({
	modelValue: { type: Boolean, default: false },
	implementation: { type: String, required: true },
	/** a chapter bar of get_roadmap */
	bar: { type: Object, required: true },
})
const emit = defineEmits(["update:modelValue", "proposed"])

const form = reactive({ planned_start: "", target_date: "", target_level: "", reason: "" })
const saving = ref(false)
const error = ref("")
const preview = ref(null)
const previewError = ref("")

const openDates = computed(() => openProposal(props.bar, "Dates"))
const openLevel = computed(() => openProposal(props.bar, "Target level"))
const levelOptions = [1, 2, 3, 4, 5, 6].map((n) => ({ label: `L${n}`, value: String(n) }))
const toSend = computed(() => proposalsToSend(props.bar, form))

watch(
	() => [props.modelValue, props.bar.name],
	() => {
		if (!props.modelValue) return
		Object.assign(form, {
			planned_start: props.bar.planned_start || "",
			target_date: props.bar.target_date || "",
			target_level: props.bar.target_level ? String(props.bar.target_level) : "",
			reason: "",
		})
		error.value = ""
		preview.value = null
		previewError.value = ""
	},
	{ immediate: true }
)

// What the new dates do, asked again shortly after the dates stop changing.
let previewTimer = null
let previewId = 0
watch(
	() => [form.planned_start, form.target_date],
	([start, end]) => {
		clearTimeout(previewTimer)
		if (!props.modelValue || openDates.value || (start === props.bar.planned_start && end === props.bar.target_date)) {
			preview.value = null
			previewError.value = ""
			return
		}
		previewTimer = setTimeout(() => loadPreview(start, end), 300)
	}
)

async function loadPreview(start, end) {
	const id = ++previewId
	try {
		const result = await call(`${spaConfig.api}.preview_chapter_dates`, {
			implementation: props.implementation,
			chapter: props.bar.chapter,
			planned_start: start || null,
			target_date: end || null,
		})
		if (id !== previewId) return
		preview.value = result
		previewError.value = ""
	} catch (e) {
		if (id !== previewId) return
		preview.value = null
		previewError.value = e?.messages?.[0] || e?.message || __("Could not check the new dates")
	}
}

function close() {
	emit("update:modelValue", false)
}

async function submit() {
	if (!form.reason.trim()) {
		error.value = __("Give a short reason.")
		return
	}
	saving.value = true
	error.value = ""
	let sent = 0
	try {
		// one proposal per type (dates, target level), each decided on its own
		for (const proposal of toSend.value) {
			await call(`${CHANGE_API}.propose_change`, {
				implementation: props.implementation,
				target_doctype: "Implementation Chapter",
				target_name: props.bar.chapter,
				change_type: proposal.change_type,
				proposed_values: JSON.stringify(proposal.values),
				reason: form.reason.trim(),
			})
			sent++
		}
		notifySuccess(__("Proposed. The other side decides now."))
		close()
	} catch (e) {
		error.value = e?.messages?.[0] || e?.message || __("Could not send the proposal")
	} finally {
		saving.value = false
		if (sent) emit("proposed")
	}
}
</script>
