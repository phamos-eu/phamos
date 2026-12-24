<template>
	<!--
		Several people selected with ⌘/Ctrl (PM, 2026-11-22; a dialog in the middle of the map since
		2026-12-23): go to them, chat, see the shared chats, or set a meeting point for all. Dragged by
		its top, so it can leave the chips free one still wants to add; the place is remembered.
	-->
	<div
		ref="box"
		class="ophice-card ophice-z-cards absolute w-[22rem] p-2 text-sm text-ink-gray-9"
		:class="{ 'people-dialog--middle': !style, 'opacity-90': dragging }"
		:style="style"
		role="dialog"
		:aria-label="__('{0} people', [people.length])"
		data-no-pan
		data-testid="people-dialog"
	>
		<div
			class="flex cursor-grab touch-none select-none items-center gap-2 px-1.5 pb-2"
			:class="{ 'cursor-grabbing': dragging }"
			:title="__('Drag to move, double-click to put it back')"
			data-testid="people-dialog-handle"
			@pointerdown="start"
			@dblclick="$event.target.closest('button') || reset()"
		>
			<span class="flex flex-shrink-0 -space-x-1.5">
				<span v-for="person in people.slice(0, 5)" :key="person.user" class="rounded-full ring-2 ring-surface-white" :title="person.full_name">
					<UserAvatar :name="person.user" :label="person.full_name" :image="person.user_image" size="sm" />
				</span>
			</span>
			<span class="min-w-0 flex-1 truncate font-medium" :title="names" data-testid="selection-count">{{ __("{0} people", [people.length]) }}</span>
			<button
				type="button"
				class="rounded p-0.5 text-ink-gray-5 hover:bg-surface-gray-2"
				:title="__('Clear the selection (Esc)')"
				data-testid="selection-clear"
				@click="$emit('close')"
			>
				<FeatherIcon name="x" class="h-4 w-4" />
			</button>
		</div>
		<div class="flex flex-wrap items-center gap-1.5 px-1.5 pb-1">
			<GoToButton :disabled="!anyOnMap" @go="(mode) => $emit('go', mode)" />
			<!-- Chat with exactly us (#2467). Guests have no Raven; they are left out. -->
			<span class="flex items-center">
				<Button
					size="sm"
					variant="subtle"
					:disabled="!chatUsers.length || opening"
					:title="chatUsers.length ? __('Chat with the people selected') : __('Guests have no Raven chat')"
					class="whitespace-nowrap rounded-r-none"
					data-testid="selection-chat"
					@click="$emit('chat')"
				>
					<template #prefix><FeatherIcon name="message-circle" class="h-3.5 w-3.5" /></template>
					{{ __("Chat") }}
				</Button>
				<Button
					size="sm"
					variant="subtle"
					:disabled="!chatUsers.length || opening"
					:title="__('New chat: another chat with the same people, for a separate topic')"
					:aria-label="__('New chat')"
					class="rounded-l-none border-l border-outline-gray-2"
					data-testid="selection-new-chat"
					@click="$emit('new-chat')"
				>
					<FeatherIcon name="plus" class="h-3.5 w-3.5" />
				</Button>
			</span>
			<!-- Their calendars side by side (#2481), guests left out here too. -->
			<Button
				v-if="calendars"
				size="sm"
				variant="subtle"
				:disabled="!chatUsers.length || chatUsers.length > MAX_PEOPLE"
				:title="
					chatUsers.length > MAX_PEOPLE
						? __('{0} people at most', [MAX_PEOPLE])
						: chatUsers.length
							? __('Show their calendars')
							: __('Guests have no calendar here')
				"
				class="whitespace-nowrap"
				data-testid="selection-calendar"
				@click="$emit('calendar')"
			>
				<template #prefix><FeatherIcon name="calendar" class="h-3.5 w-3.5" /></template>
				{{ __("Calendar") }}
			</Button>
			<Button
				size="sm"
				variant="subtle"
				:disabled="people.every((p) => p.guest)"
				:title="__('Set a meeting point for you and the people selected')"
				class="whitespace-nowrap"
				data-testid="selection-meeting-point"
				@click="$emit('pin')"
			>
				<template #prefix><FeatherIcon name="map-pin" class="h-3.5 w-3.5" /></template>
				{{ __("Meeting point") }}
			</Button>
		</div>
		<!-- Every chat shared with them (#2468). -->
		<SharedChats v-if="chatUsers.length" :users="chatUsers" :guests="guests" @open="(channel) => $emit('open-channel', channel)" />
	</div>
</template>

<script setup>
import { computed, ref } from "vue"
import { Button, FeatherIcon } from "frappe-ui"
import UserAvatar from "@spa/components/UserAvatar.vue"
import { MAX_PEOPLE } from "@spa/calendar/people.js"
import { __ } from "@spa/utils/i18n.js"
import GoToButton from "./GoToButton.vue"
import SharedChats from "./SharedChats.vue"
import { useMovable } from "../composables/useMovable.js"

const props = defineProps({
	/** [{ user, full_name, user_image, guest }], two or more */
	people: { type: Array, required: true },
	/** Who of them can chat (no guests) */
	chatUsers: { type: Array, required: true },
	/** At least one of them is on the map */
	anyOnMap: { type: Boolean, default: false },
	/** A chat is just being opened */
	opening: { type: Boolean, default: false },
	/** Calendars of colleagues can be shown here */
	calendars: { type: Boolean, default: false },
})
defineEmits(["close", "go", "chat", "new-chat", "pin", "open-channel", "calendar"])

const box = ref(null)
const { style, dragging, start, reset } = useMovable("phamos_ophice_people_dialog", box)
const guests = computed(() => props.people.filter((p) => p.guest).map((p) => p.full_name))
const names = computed(() => props.people.map((p) => p.full_name).join(", "))
</script>

<style scoped>
/* In the middle; its top stays put while the list below it loads or unfolds. */
.people-dialog--middle {
	left: 50%;
	top: max(8px, 50% - 11rem);
	transform: translateX(-50%);
}
</style>
