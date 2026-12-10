<template>
	<!-- The reason for a Reject, Withdraw or Dispute (#2242), driven by useDecision's `dialog`.
	     The reason field takes the focus; Cmd/Ctrl+Enter sends, Esc cancels. -->
	<Dialog
		v-model="dialog.open"
		:options="{
			title: dialog.title,
			actions: [
				{ label: __('Cancel'), variant: 'subtle', onClick: () => (dialog.open = false) },
				{ label: dialog.confirm, variant: 'solid', loading: busy, onClick: () => $emit('submit') },
			],
		}"
	>
		<template #body-content>
			<div ref="body" class="flex flex-col gap-3">
				<p class="text-sm text-ink-gray-7">{{ dialog.target }}</p>
				<FormControl
					v-model="dialog.reason"
					type="textarea"
					:label="dialog.required ? __('Reason') : __('Reason (optional)')"
					:rows="3"
					@keydown.meta.enter.prevent="!busy && $emit('submit')"
					@keydown.ctrl.enter.prevent="!busy && $emit('submit')"
				/>
				<ErrorMessage :message="dialog.error" />
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { nextTick, ref, watch } from "vue"
import { __ } from "@spa/utils/i18n.js"

const props = defineProps({
	/** useDecision's reactive dialog state; edited in place */
	dialog: { type: Object, required: true },
	busy: { type: Boolean, default: false },
})
defineEmits(["submit"])

// The dialog's focus trap puts the focus on its first button; the reason is what to type.
const body = ref(null)
watch(
	() => props.dialog.open,
	async (open) => {
		if (!open) return
		await nextTick()
		setTimeout(() => body.value?.querySelector("textarea")?.focus(), 0)
	}
)
</script>
