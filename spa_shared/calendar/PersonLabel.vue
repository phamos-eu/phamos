<template>
	<!-- One of the people whose calendars are shown (#2481): in the row above the week with their
	     colour, or as the head of their own column. -->
	<div class="group flex min-w-0 text-xs text-ink-gray-8" :class="column ? 'flex-col items-center gap-0.5' : 'items-center gap-1.5'">
		<span class="flex min-w-0 max-w-full items-center gap-1.5">
			<UserAvatar v-if="column" class="flex-none" :name="person.id" :label="person.label" :image="person.image" size="xs" />
			<span v-else class="h-2.5 w-2.5 flex-none rounded-sm" :style="{ background: person.color }" aria-hidden="true" />
			<span class="truncate font-medium" :title="[person.label, person.status].filter(Boolean).join(' · ')">{{ person.label }}</span>
			<button
				v-if="removable && !person.mine"
				type="button"
				class="flex-none rounded p-0.5 text-ink-gray-5 hover:bg-surface-gray-3 hover:text-ink-gray-9 focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
				:title="__('Remove {0}', [person.label])"
				:aria-label="__('Remove {0}', [person.label])"
				@click="emit('remove')"
			>
				<FeatherIcon name="x" class="h-3 w-3" />
			</button>
		</span>
		<!-- in a column, one line: what is missing says the column itself -->
		<template v-if="column">
			<AskButton v-if="person.available" :person="person" :asking="asking" :wrap="false" @ask="emit('ask')" />
		</template>
		<template v-else>
			<span v-if="person.status" class="truncate text-ink-gray-6">{{ person.status }}</span>
			<AskButton :person="person" :asking="asking" :wrap="false" @ask="emit('ask')" />
		</template>
	</div>
</template>

<script setup>
import { FeatherIcon } from "frappe-ui"
import UserAvatar from "@spa/components/UserAvatar.vue"
import { __ } from "@spa/utils/i18n.js"
import AskButton from "./AskButton.vue"

defineProps({
	person: { type: Object, required: true },
	asking: { type: String, default: "" },
	removable: { type: Boolean, default: false },
	/** above a column of its own */
	column: { type: Boolean, default: false },
})
const emit = defineEmits(["ask", "remove"])
</script>
