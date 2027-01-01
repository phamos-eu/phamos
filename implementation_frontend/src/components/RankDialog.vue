<template>
	<!-- Set the order of chapters, or of a chapter's milestones (#2552). phamos' order applies at
	     once and the customer confirms it; a customer's is a proposal (ranking.py). -->
	<Dialog
		:model-value="modelValue"
		:options="{
			title,
			size: 'lg',
			actions: [
				{ label: __('Cancel'), variant: 'subtle', onClick: close },
				{ label: isInternal ? __('Save order') : __('Propose order'), variant: 'solid', loading: saving, disabled: unchanged, onClick: submit },
			],
		}"
		@update:model-value="emit('update:modelValue', $event)"
	>
		<template #body-content>
			<div class="flex flex-col gap-3">
				<p class="text-sm text-ink-gray-7">{{ __("When two need the same people in a week, the higher one gets them first. Both can run in parallel, and no dates move.") }}</p>
				<ol ref="list" class="flex max-h-[45vh] flex-col overflow-y-auto rounded-lg border border-outline-gray-2">
					<li v-for="(item, index) in order" :key="item.name" class="flex items-center gap-2 border-b border-outline-gray-1 px-3 py-1.5 text-sm last:border-b-0">
						<span class="w-6 shrink-0 text-right tabular-nums text-ink-gray-5">{{ index + 1 }}</span>
						<span class="min-w-0 flex-1 text-ink-gray-9">{{ item.title }}</span>
						<Button size="sm" variant="ghost" :disabled="index === 0" icon="arrow-up" :label="__('Move up: {0}', [item.title])" :data-move="`${item.name}:-1`" @click="move(index, -1)" />
						<Button size="sm" variant="ghost" :disabled="index === order.length - 1" icon="arrow-down" :label="__('Move down: {0}', [item.title])" :data-move="`${item.name}:1`" @click="move(index, 1)" />
					</li>
				</ol>
				<FormControl
					v-model="reason"
					type="textarea"
					:label="__('Reason')"
					:description="isInternal ? __('Required: the customer reads it before confirming.') : __('Required: the other side reads it before deciding.')"
					:rows="2"
					@keydown.meta.enter.prevent="submit"
					@keydown.ctrl.enter.prevent="submit"
				/>
				<FormControl v-if="meetingOptions.length > 1" v-model="meeting" type="select" :label="__('Decided in meeting (optional)')" :options="meetingOptions" />
				<ErrorMessage :message="error" />
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { computed, nextTick, ref, watch } from "vue"
import { call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { notifySuccess } from "@spa/utils/notify.js"
import { AWAITING } from "../utils/decisions.js"
import { moved, sameOrder } from "../utils/ranking.js"

const props = defineProps({
	modelValue: { type: Boolean, default: false },
	implementation: { type: String, required: true },
	title: { type: String, required: true },
	/** "Implementation" (its chapters) or "Implementation Chapter" (its milestones) */
	targetDoctype: { type: String, required: true },
	targetName: { type: String, required: true },
	/** [{ name, title }] in the current order */
	items: { type: Array, required: true },
	isInternal: { type: Boolean, default: false },
	/** phamos only: the implementation's latest Stakeholder Meetings, [{ name, label }] */
	meetings: { type: Array, default: () => [] },
})
const emit = defineEmits(["update:modelValue", "saved"])

const order = ref([])
const reason = ref("")
const meeting = ref("")
const meetingOptions = computed(() => [{ label: "—", value: "" }, ...props.meetings.map((m) => ({ label: m.label, value: m.name }))])
const saving = ref(false)
const error = ref("")
const list = ref(null)
const unchanged = computed(() => sameOrder(order.value, props.items))

watch(
	() => props.modelValue,
	(open) => {
		if (!open) return
		order.value = [...props.items]
		reason.value = ""
		meeting.value = ""
		error.value = ""
	},
	{ immediate: true }
)

// The focus stays on the moved item, so the keyboard can move it on; at an end, on its other button.
async function move(index, step) {
	const { name } = order.value[index]
	order.value = moved(order.value, index, step)
	await nextTick()
	const button = (direction) => list.value?.querySelector(`[data-move="${CSS.escape(`${name}:${direction}`)}"]`)
	const same = button(step)
	;(same && !same.disabled ? same : button(-step))?.focus()
}

function close() {
	emit("update:modelValue", false)
}

async function submit() {
	if (saving.value || unchanged.value) return
	if (!reason.value.trim()) {
		error.value = __("Give a short reason.")
		return
	}
	saving.value = true
	error.value = ""
	try {
		const status = await call("phamos.phamos.doctype.implementation_change.ranking.save_ranking", {
			implementation: props.implementation,
			target_doctype: props.targetDoctype,
			target_name: props.targetName,
			ranking: JSON.stringify(order.value.map((item) => item.name)),
			reason: reason.value.trim(),
			...(meeting.value ? { stakeholder_meeting: meeting.value } : {}),
		})
		notifySuccess(
			{
				Proposed: __("Proposed. The other side decides now."),
				[AWAITING]: __("Saved. The customer is asked to confirm it."),
			}[status] || __("Saved.")
		)
		close()
		emit("saved")
	} catch (e) {
		error.value = e?.messages?.[0] || e?.message || __("Could not save the order")
	} finally {
		saving.value = false
	}
}
</script>
