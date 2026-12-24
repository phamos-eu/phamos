<template>
	<!-- Everything for one person (PM, 2026-12-23: no bar at the bottom any more): go to them, meet,
	     chat (#2063), their day (#2481), and every chat we share (#2468); chats open in the box over the map (#2467). -->
	<div
		ref="root"
		class="fixed w-[22rem] rounded-xl border border-outline-gray-2 bg-surface-white p-2 text-sm text-ink-gray-9 shadow-2xl outline-none"
		:style="position"
		role="dialog"
		:aria-label="__('Chat with {0}', [person.full_name])"
		data-testid="chat-with"
		tabindex="-1"
		@keydown.esc.stop.prevent="dismiss"
	>
		<div class="flex items-center gap-2 px-1.5 pb-2">
			<UserAvatar :name="person.user" :label="person.full_name" :image="person.user_image" size="sm" />
			<span class="min-w-0 flex-1 truncate font-medium">{{ person.full_name }}</span>
			<button type="button" class="rounded p-0.5 text-ink-gray-5 hover:bg-surface-gray-2" :title="__('Close')" @click="dismiss">
				<FeatherIcon name="x" class="h-4 w-4" />
			</button>
		</div>
		<!-- Find people (PM, 2026-11-22): go to them, or call them to a meeting point. Not here
		     (#2448): their flag is where to find them; Go to flies next to it. -->
		<div class="flex flex-wrap items-center gap-1.5 px-1.5 pb-2" data-testid="chat-with-actions">
			<GoToButton v-if="onMap" @go="(mode) => $emit('go', mode)" />
			<GoToButton v-else-if="flag" :label="__('Go to their flag')" data-testid="chat-with-flag" @go="(mode) => $emit('flag', mode)" />
			<!-- Our direct message, or another chat of the two of us for a separate topic. -->
			<span class="flex items-center">
				<Button size="sm" variant="subtle" class="whitespace-nowrap rounded-r-none" :title="__('Direct message')" data-testid="chat-with-dm" @click="act('open-dm')">
					<template #prefix><FeatherIcon name="message-circle" class="h-3.5 w-3.5" /></template>
					{{ __("Chat") }}
				</Button>
				<Button
					size="sm"
					variant="subtle"
					class="rounded-l-none border-l border-outline-gray-2"
					:title="__('New chat: another chat with the same people, for a separate topic')"
					:aria-label="__('New chat')"
					data-testid="chat-with-new"
					@click="act('new-chat')"
				>
					<FeatherIcon name="plus" class="h-3.5 w-3.5" />
				</Button>
			</span>
			<!-- Also for someone not on the map: they see the pin when they are here again. Guests have
			     their own dialog and invite (#2084). -->
			<Button size="sm" variant="subtle" :title="__('Set a meeting point for the two of you')" class="whitespace-nowrap" data-testid="meeting-point" @click="$emit('pin')">
				<template #prefix><FeatherIcon name="map-pin" class="h-3.5 w-3.5" /></template>
				{{ __("Meeting point") }}
			</Button>
		</div>
		<CalendarStrip v-if="calendars" :person="person" @open="act('open-calendar')" />
		<div v-if="person.working_on" class="px-1.5 pb-2">
			<p class="pb-1 text-xs font-medium text-ink-gray-5">{{ __("Working on") }}</p>
			<WorkingOnCard :card="person.working_on" />
		</div>
		<SharedChats :users="[person.user]" @open="(channel) => act('open-channel', channel)" />
	</div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from "vue"
import { Button, FeatherIcon } from "frappe-ui"
import CalendarStrip from "./CalendarStrip.vue"
import GoToButton from "./GoToButton.vue"
import UserAvatar from "@spa/components/UserAvatar.vue"
import SharedChats from "./SharedChats.vue"
import WorkingOnCard from "./WorkingOnCard.vue"
import { __ } from "@spa/utils/i18n.js"

const props = defineProps({
	/** { user, full_name, user_image } */
	person: { type: Object, required: true },
	/** where it was asked for: { x, y } in px of the window */
	at: { type: Object, required: true },
	/** Their chip is on the map: Go to and Meeting point. */
	onMap: { type: Boolean, default: false },
	/** Their flag (#2129) when their chip is not on the map: Go to flies next to it (#2448). */
	flag: { type: Object, default: null },
	/** Calendars of colleagues can be shown here (#2481) */
	calendars: { type: Boolean, default: false },
})
const emit = defineEmits(["close", "dismiss", "go", "pin", "flag", "open-dm", "new-chat", "open-channel", "open-calendar"])

const root = ref(null)
// As high as it is right now: the list of chats loads after it opened, and grows with "Show all".
const height = ref(260)
let observer = null

// Next to the click, kept inside the window.
const position = computed(() => ({
	left: `${Math.max(8, Math.min(window.innerWidth - (root.value?.offsetWidth || 352) - 8, props.at.x + 8))}px`,
	top: `${Math.max(8, Math.min(window.innerHeight - height.value - 8, props.at.y + 8))}px`,
}))

// Closed by hand: I am done with this person, so they are not selected any more either.
function dismiss() {
	emit("dismiss")
	emit("close")
}

function act(event, ...args) {
	emit(event, ...args)
	emit("close")
}

function onPointerDown(event) {
	if (root.value && !root.value.contains(event.target)) emit("close")
}

onMounted(() => {
	root.value?.focus()
	if (typeof ResizeObserver !== "undefined") {
		observer = new ResizeObserver(() => (height.value = root.value?.offsetHeight || height.value))
		observer.observe(root.value)
	}
	// After this click: the click that opened the menu must not close it again.
	setTimeout(() => window.addEventListener("pointerdown", onPointerDown, true))
})
onBeforeUnmount(() => {
	observer?.disconnect()
	window.removeEventListener("pointerdown", onPointerDown, true)
})
</script>
