<template>
	<!-- One message of a channel chat: mine on the right, the others' on the left in their colour. -->
	<div class="flex flex-col" :class="mine ? 'items-end' : 'items-start'">
		<div
			class="channel-msg max-w-[85%] rounded-lg px-2 py-1 leading-snug"
			:class="{ 'channel-msg--mine': mine, 'channel-msg--open': open, 'channel-msg--click': clickable, 'channel-msg--compact': compact }"
			:style="mine ? null : { '--hue': ringHue(message.owner) }"
			:title="clickable ? __('Click to reply in a thread') : ''"
			data-testid="channel-chat-message"
			@click="onClick"
		>
			<div class="flex items-baseline gap-1.5" :class="{ 'justify-end': mine }">
				<span v-if="!mine" class="channel-msg__name font-semibold">{{ message.full_name || nameOf(message.owner) }}</span>
				<span class="text-[10px] opacity-60">{{ time }}</span>
			</div>
			<div class="break-words" :class="compact && !open ? 'channel-msg__clamp' : 'whitespace-pre-wrap'">{{ message.text }}</div>
		</div>
		<!-- A thread on it, as in Raven: how many replies (a click opens it too). -->
		<button
			v-if="clickable && (message.replies || 0) > 0"
			type="button"
			class="channel-msg__replies mt-0.5 px-1 text-[10px] font-semibold"
			data-testid="channel-chat-replies"
			@click="emit('open')"
		>
			{{ message.replies === 1 ? __("1 reply") : __("{0} replies", [message.replies]) }}
		</button>
	</div>
</template>

<script setup>
import { computed } from "vue"
import { __ } from "@spa/utils/i18n.js"
import { ringHue } from "../utils/ophiceColor.js"
import { messageTime } from "../composables/useChannelSpaces.js"

const props = defineProps({
	message: { type: Object, required: true },
	me: { type: String, required: true },
	nameOf: { type: Function, required: true },
	/** In the channel: a click opens the message's thread. In a thread: just a message. */
	clickable: { type: Boolean, default: false },
	/** Its thread is the one open (beside or over the channel). */
	open: { type: Boolean, default: false },
	/** In the narrow channel column beside a thread: two lines at most (the open one in full). */
	compact: { type: Boolean, default: false },
})
const emit = defineEmits(["open"])

const mine = computed(() => props.message.owner === props.me)
const time = computed(() => {
	const t = messageTime(props.message)
	return Number.isNaN(t) ? "" : new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
})

function onClick() {
	// Selecting text to copy is not a click on the message.
	if (!props.clickable || window.getSelection?.()?.toString()) return
	emit("open")
}
</script>

<style scoped>
/* Others: a light tint of their colour, the name in it (as their ring on the map). */
.channel-msg {
	background: hsl(var(--hue, 210) 60% 40% / 0.35);
}
.channel-msg__name {
	color: hsl(var(--hue, 210) 80% 75%);
}
.channel-msg--mine {
	background: rgba(37, 99, 235, 0.55);
}
.channel-msg--click {
	cursor: pointer;
}
.channel-msg--click:hover {
	outline: 1px solid rgba(255, 255, 255, 0.35);
}
/* The message whose thread is open: marked in the colour that edges the thread. */
.channel-msg--open {
	outline: 2px solid hsl(var(--area-h, 210) 85% 72%);
}
/* Beside a thread it points at it. */
.channel-msg--compact {
	max-width: 100%;
	position: relative;
}
.channel-msg--compact.channel-msg--open::after {
	content: "";
	position: absolute;
	top: 50%;
	right: -9px;
	transform: translateY(-50%);
	border: 6px solid transparent;
	border-left-color: hsl(var(--area-h, 210) 85% 72%);
}
.channel-msg__clamp {
	display: -webkit-box;
	-webkit-line-clamp: 2;
	-webkit-box-orient: vertical;
	overflow: hidden;
}
.channel-msg__replies {
	color: hsl(var(--area-h, 210) 80% 80%);
}
.channel-msg__replies:hover {
	text-decoration: underline;
}
</style>
