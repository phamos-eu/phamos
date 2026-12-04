<template>
	<!-- The reason for a Reject, Withdraw or Dispute (#2242), driven by useDecision's `dialog`. -->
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
			<div class="flex flex-col gap-3">
				<p class="text-sm text-ink-gray-7">{{ dialog.target }}</p>
				<FormControl v-model="dialog.reason" type="textarea" :label="dialog.required ? __('Reason') : __('Reason (optional)')" :rows="3" />
				<ErrorMessage :message="dialog.error" />
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import { __ } from "@spa/utils/i18n.js"

defineProps({
	/** useDecision's reactive dialog state; edited in place */
	dialog: { type: Object, required: true },
	busy: { type: Boolean, default: false },
})
defineEmits(["submit"])
</script>
