<template>
	<!-- One message of a channel chat: mine on the right, the others' on the left in their colour. -->
	<!-- Folded aside while another message's thread is open: small, faded, all on the left. -->
	<div class="channel-msg-row relative flex flex-col" :class="mine && !compact ? 'items-end' : 'items-start'">
		<!-- On hover (#2476): one click reacts, or quotes the message in a reply. Just above the bubble's
		     outer corner, as in Raven, so it covers none of its text. -->
		<div
			v-if="actions && !compact && !message.pending"
			class="channel-msg__actions absolute -top-5 z-10 flex items-center gap-0.5 rounded-lg px-1 py-0.5"
			:class="mine ? 'right-1' : 'left-1'"
			data-testid="channel-chat-actions"
		>
			<button
				v-for="emoji in reactWith"
				:key="emoji"
				type="button"
				class="channel-msg__action"
				:title="__('React with {0}', [emoji])"
				data-testid="channel-chat-react"
				@click.stop="emit('react', emoji)"
			>
				{{ emoji }}
			</button>
			<button
				v-if="quotable"
				type="button"
				class="channel-msg__action"
				:title="__('Reply with a quote')"
				data-testid="channel-chat-quote"
				@click.stop="emit('quote')"
			>
				<FeatherIcon name="corner-up-left" class="h-3 w-3" />
			</button>
		</div>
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
			<!-- A reply quotes the message it answers, as Raven does (#2476). -->
			<div v-if="message.reply_to && !compact" class="channel-msg__quote mb-0.5 rounded px-1.5 py-0.5 text-[10px]" data-testid="channel-chat-quoted">
				<span class="font-semibold">{{ message.reply_to.full_name || nameOf(message.reply_to.owner) }}</span>
				<span class="channel-msg__clamp opacity-80">{{ message.reply_to.text }}</span>
			</div>
			<div class="break-words" :class="compact ? 'channel-msg__clamp' : 'whitespace-pre-wrap'">{{ message.text }}<span
					v-if="mine && !compact && time"
					class="channel-msg__time"
				>{{ time }}</span></div>
		</div>
		<!-- Reactions, Raven's own: the emoji and how many; mine marked; a click gives or takes mine. -->
		<div v-if="!compact && message.reactions?.length" class="mt-0.5 flex flex-wrap gap-1" data-testid="channel-chat-reactions">
			<button
				v-for="r in message.reactions"
				:key="r.emoji"
				type="button"
				class="channel-msg__reaction rounded-full px-1.5 text-[11px] leading-5"
				:class="{ 'channel-msg__reaction--mine': r.users.includes(me) }"
				:title="r.users.map(nameOf).join(', ')"
				:disabled="!actions"
				data-testid="channel-chat-reaction"
				@click.stop="emit('react', r.emoji)"
			>
				{{ r.emoji }} {{ r.count }}
			</button>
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
import { FeatherIcon } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { QUICK_REACTIONS } from "@spa/utils/chatExtras.js"
import { messageTime, ringHue } from "@spa/utils/channelChat.js"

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
	/** Reactions on (#2476): the hover bar and clickable reactions. */
	actions: { type: Boolean, default: false },
	/** The hover bar offers to quote the message in a reply (in the channel, not in a thread). */
	quotable: { type: Boolean, default: false },
})
const emit = defineEmits(["open", "react", "quote"])
const reactWith = QUICK_REACTIONS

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
/* The hover bar: only while the pointer is on the message (or a key is in the bar). */
.channel-msg__actions {
	display: none;
	background: rgba(0, 0, 0, 0.75);
	white-space: nowrap;
}
.channel-msg-row:hover .channel-msg__actions,
.channel-msg__actions:focus-within {
	display: flex;
}
.channel-msg__action {
	border-radius: 0.375rem;
	padding: 0 0.2rem;
	font-size: 0.8125rem;
	line-height: 1.25rem;
}
.channel-msg__action:hover {
	background: rgba(255, 255, 255, 0.2);
}
.channel-msg__quote {
	display: flex;
	flex-direction: column;
	border-left: 2px solid rgba(255, 255, 255, 0.6);
	background: rgba(0, 0, 0, 0.2);
}
.channel-msg__reaction {
	background: rgba(0, 0, 0, 0.3);
	border: 1px solid rgba(255, 255, 255, 0.15);
}
.channel-msg__reaction:not(:disabled):hover {
	border-color: rgba(255, 255, 255, 0.5);
}
.channel-msg__reaction--mine {
	border-color: hsl(221 90% 70%);
	background: rgba(37, 99, 235, 0.35);
}
.channel-msg__replies {
	color: hsl(var(--area-h, 210) 80% 80%);
}
.channel-msg__replies:hover {
	text-decoration: underline;
}
</style>
