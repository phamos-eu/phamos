<template>
	<!-- Propose new dates, a new target level or a new estimate for one agreed chapter (#2243, #2219 decision 1).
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
				{ label: __('Propose'), variant: 'solid', loading: saving, disabled: !toSend.length && !estimateError, onClick: submit },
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

				<div class="grid grid-cols-2 gap-3">
					<FormControl v-model="form.estimate_from" type="number" min="0" step="any" :label="__('Estimate from (hours)')" :disabled="Boolean(openEstimate)" />
					<FormControl v-model="form.estimate_to" type="number" min="0" step="any" :label="__('Estimate to (hours)')" :disabled="Boolean(openEstimate)" />
				</div>
				<p v-if="openEstimate" class="text-xs text-ink-gray-5">{{ __("An estimate proposal is open; decide on it first.") }}</p>

				<DateEffect
					v-if="modelValue && datesChanged"
					class="rounded-lg bg-surface-gray-2 px-3 py-2 text-sm"
					:implementation="implementation"
					:chapter="bar.chapter"
					:start="form.planned_start"
					:end="form.target_date"
					:delay="300"
					show-error
				/>

				<!-- New dates may follow from a new order of the work (#2552) -->
				<FormControl v-if="datesChanged && orderOptions.length > 1" v-model="form.follows_from" type="select" :label="__('Follows from (optional)')" :options="orderOptions" />

				<!-- Cmd/Ctrl+Enter proposes from the reason, the last thing filled in -->
				<FormControl
					v-model="form.reason"
					type="textarea"
					:label="__('Reason')"
					:description="__('Required: the other side reads it before deciding.')"
					:rows="3"
					@keydown.meta.enter.prevent="submit"
					@keydown.ctrl.enter.prevent="submit"
				/>
				<ErrorMessage :message="error" />
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from "vue"
import dayjs from "dayjs"
import { call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { notifySuccess } from "@spa/utils/notify.js"
import DateEffect from "./DateEffect.vue"
import spaConfig from "../config"
import { CHANGE_API, isOrderInForce } from "../utils/decisions.js"
import { estimateToPropose } from "../utils/hours.js"
import { openProposal, proposalsToSend } from "../utils/roadmapView.js"

const props = defineProps({
	modelValue: { type: Boolean, default: false },
	implementation: { type: String, required: true },
	/** a chapter bar of get_roadmap */
	bar: { type: Object, required: true },
})
const emit = defineEmits(["update:modelValue", "proposed"])

const form = reactive({ planned_start: "", target_date: "", target_level: "", estimate_from: "", estimate_to: "", reason: "", follows_from: "" })
const saving = ref(false)
const error = ref("")

const openDates = computed(() => openProposal(props.bar, "Dates"))
const openLevel = computed(() => openProposal(props.bar, "Target level"))
const openEstimate = computed(() => openProposal(props.bar, "Estimate"))
const estimateError = computed(() => (openEstimate.value ? null : estimateToPropose(props.bar, form).error))
// levels 1 to 6 (#1694); the empty choice only for a chapter without a target level, since a
// level can't be proposed away
const levelOptions = computed(() => [
	...(props.bar.target_level ? [] : [{ label: "—", value: "" }]),
	...[1, 2, 3, 4, 5, 6].map((n) => ({ label: `L${n}`, value: String(n) })),
])
// the effect shows only for dates that differ from the chapter's and aren't already proposed
const datesChanged = computed(
	() => !openDates.value && (form.planned_start !== (props.bar.planned_start || "") || form.target_date !== (props.bar.target_date || ""))
)
const toSend = computed(() => proposalsToSend(props.bar, form))

watch(
	() => [props.modelValue, props.bar.name],
	() => {
		if (!props.modelValue) return
		Object.assign(form, {
			planned_start: props.bar.planned_start || "",
			target_date: props.bar.target_date || "",
			target_level: props.bar.target_level ? String(props.bar.target_level) : "",
			estimate_from: props.bar.estimate_from ? String(props.bar.estimate_from) : "",
			estimate_to: props.bar.estimate_to ? String(props.bar.estimate_to) : "",
			reason: "",
			follows_from: "",
		})
		error.value = ""
		loadOrders()
	},
	{ immediate: true }
)

// The orders new dates can follow from, newest first. The field is optional: without it the
// proposal works as before, so a failure here stays quiet.
const orderOptions = ref([])
async function loadOrders() {
	orderOptions.value = []
	try {
		const { changes } = await call(`${spaConfig.api}.get_changes`, { implementation: props.implementation })
		orderOptions.value = [
			{ label: "—", value: "" },
			...changes.filter(isOrderInForce).map((c) => ({ label: `${c.target.label}, ${dayjs(c.applied_on).format("D MMM YYYY")}`, value: c.name })),
		]
	} catch {
		// see above
	}
}

function close() {
	emit("update:modelValue", false)
}

async function submit() {
	if (saving.value) return
	if (estimateError.value) {
		error.value = __(estimateError.value)
		return
	}
	if (!toSend.value.length) return
	if (!form.reason.trim()) {
		error.value = __("Give a short reason.")
		return
	}
	saving.value = true
	error.value = ""
	let sent = 0
	try {
		// one proposal per type (dates, target level, estimate), each decided on its own
		for (const proposal of toSend.value) {
			await call(`${CHANGE_API}.propose_change`, {
				implementation: props.implementation,
				target_doctype: "Implementation Chapter",
				target_name: props.bar.chapter,
				change_type: proposal.change_type,
				proposed_values: JSON.stringify(proposal.values),
				reason: form.reason.trim(),
				...(proposal.change_type === "Dates" && form.follows_from ? { follows_from: form.follows_from } : {}),
			})
			sent++
		}
		notifySuccess(__("Proposed. The other side decides now."))
		close()
	} catch (e) {
		const message = e?.messages?.[0] || e?.message || __("Could not send the proposal")
		// a part went through and the rest didn't: say so, or it reads as if nothing was sent
		error.value = sent ? __("Only a part was proposed. Not proposed: {0}", [`${__(toSend.value[sent]?.change_type || "")} – ${message}`]) : message
	} finally {
		saving.value = false
		if (sent) emit("proposed")
	}
}
</script>
