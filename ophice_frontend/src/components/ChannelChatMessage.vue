<template>
	<!-- One message of a channel chat: mine on the right, the others' on the left in their colour. -->
	<!-- Folded aside while another message's thread is open: small, faded, all on the left. -->
	<div class="flex flex-col" :class="mine && !compact ? 'items-end' : 'items-start'">
		<div
			class="channel-msg rounded-lg px-2 py-1 leading-snug"
			:class="[
				compact ? 'channel-msg--compact' : 'max-w-[85%]',
				{ 'channel-msg--mine': mine, 'channel-msg--click': clickable },
			]"
			:style="mine ? null : { '--hue': ringHue(message.owner) }"
			:title="clickable ? (closes ? __('Click to close the thread') : __('Click to reply in a thread')) : ''"
			:tabindex="clickable ? 0 : undefined"
			:role="clickable ? 'button' : undefined"
			data-testid="channel-chat-message"
			@click="onClick"
			@keydown.enter.prevent="clickable && emit('open')"
			@keydown.space.prevent="clickable && emit('open')"
		>
			<!-- The others: name and time on top. Mine: no name, so the time sits small at the end of the
			     text, on its last line (no line of its own). -->
			<div v-if="!mine" class="flex items-baseline gap-1.5">
				<span class="channel-msg__name font-semibold">{{ message.full_name || nameOf(message.owner) }}</span>
				<span class="text-[10px] opacity-60">{{ time }}</span>
			</div>
			<div class="break-words" :class="compact ? 'channel-msg__clamp' : 'whitespace-pre-wrap'">{{ message.text }}<span
					v-if="mine && !compact && time"
					class="channel-msg__time"
				>{{ time }}</span></div>
		</div>
		<!-- A thread on it, as in Raven: how many replies (a click opens it too). -->
		<button
			v-if="clickable && !closes && !compact && (message.replies || 0) > 0"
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
	/** Another message's thread is unfolded: this one folds aside, small, faded, one line. */
	compact: { type: Boolean, default: false },
	/** On top of its unfolded thread: a click folds the thread again. */
	closes: { type: Boolean, default: false },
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
/* The others while a thread is unfolded: squeezed to the left, out of the way but in place. */
.channel-msg--compact {
	max-width: 60%;
	opacity: 0.5;
	font-size: 0.6875rem;
	padding: 0.125rem 0.5rem;
}
.channel-msg--compact:hover {
	opacity: 0.85;
}
.channel-msg__time {
	float: right;
	margin: 0.3rem 0 -0.15rem 0.5rem;
	font-size: 10px;
	line-height: 1;
	opacity: 0.6;
	white-space: nowrap;
}
.channel-msg__clamp {
	display: -webkit-box;
	-webkit-line-clamp: 1;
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
