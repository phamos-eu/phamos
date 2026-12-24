<template>
	<!-- A person's chip as in the Ophice people sidebar (#2063): the avatar in their ring colour
	     (mine blue), the status dot, and away / be right back at a glance. Faded while not online. -->
	<span class="relative inline-block flex-shrink-0 rounded-full" :class="{ 'opacity-50': !person.online }">
		<span class="block rounded-full" :style="{ boxShadow: `0 0 0 2px ${ring}` }">
			<UserAvatar :name="person.user" :label="person.full_name" :image="person.image" size="sm" />
		</span>
		<span
			class="absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full border-2 border-surface-white"
			:class="dotClass"
			data-testid="person-chip-dot"
		/>
		<span
			v-if="kind === 'away' || kind === 'brb'"
			class="absolute -left-1.5 -top-1.5 flex h-4 w-4 items-center justify-center rounded-full bg-surface-white text-ink-gray-7 shadow"
			data-testid="person-chip-badge"
		>
			<FeatherIcon :name="kind === 'away' ? 'moon' : 'coffee'" class="h-2.5 w-2.5" />
		</span>
	</span>
</template>

<script setup>
import { computed } from "vue"
import { FeatherIcon } from "frappe-ui"
import UserAvatar from "@spa/components/UserAvatar.vue"
import { ringHue } from "@spa/utils/channelChat.js"

const props = defineProps({
	/** { user, full_name, image, online, status: { kind, note, until } | null } */
	person: { type: Object, required: true },
	me: { type: String, default: "" },
})

const kind = computed(() => props.person.status?.kind || "")
const ring = computed(() => (props.person.user === props.me ? "rgb(37,99,235)" : `hsl(${ringHue(props.person.user)} 80% 45%)`))
const dotClass = computed(() => {
	if (kind.value === "away") return "bg-surface-gray-5"
	if (kind.value === "brb") return "bg-amber-500"
	return props.person.online ? "bg-green-500" : "bg-surface-gray-4"
})
</script>

