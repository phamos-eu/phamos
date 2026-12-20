<template>
	<!--
		The chat of the channel space I stand in: compact and see-through over the map, my messages
		on the right, the others' on the left in their colour. Dragged by its top strip, like Phriend;
		the place is remembered in this browser. In a meeting's column it sits docked.
		A click on a message opens its thread over the channel, like answering in iMessage (PM,
		2026-12-20): the message is lifted above the dimmed, blurred channel, its replies and a reply
		field below it. A click on the dimmed space or the cross switches back to the channel.
		Or side by side (to compare, a switch in the top strip): the box widens, the channel shrinks
		to a compact column on the left, and the message answered is marked there, pointing at the
		thread, which is edged in the same colour.
	-->
	<section
		ref="box"
		class="channel-chat pointer-events-auto flex flex-col rounded-lg text-xs text-white"
		:class="docked ? 'relative min-h-0 w-full' : ['absolute z-30', { 'channel-chat--dragging': dragging || resizing }]"
		:style="
			docked
				? { '--area-h': hue ?? 210 }
				: {
						...(place ? { left: `${place.left}px`, top: `${place.top}px` } : { left: '12px', bottom: '56px' }),
						width: `${side ? Math.round(size.width * SIDE_GROWTH) : size.width}px`,
						height: `${size.height}px`,
						'--area-h': hue ?? 210,
					}
		"
		data-no-pan
		data-testid="channel-chat"
	>
		<header
			class="flex flex-shrink-0 select-none items-center gap-1.5 border-b border-white/15 px-2.5 py-1 font-semibold"
			:class="{ 'channel-chat__handle': !docked }"
			:title="docked ? '' : __('Drag to move the chat')"
			@pointerdown="!docked && startDrag($event)"
		>
			<FeatherIcon name="message-circle" class="h-3 w-3 flex-shrink-0" />
			<span class="min-w-0 flex-1 truncate">{{ title }}</span>
			<!-- Two ways to show a thread, to compare (PM, 2026-12-20): over the channel or beside it. -->
			<button
				type="button"
				class="rounded p-0.5 opacity-70 hover:bg-white/15 hover:opacity-100"
				:title="look === 'side' ? __('Threads open beside the channel; click to open them over it') : __('Threads open over the channel; click to open them beside it')"
				data-testid="channel-chat-thread-look"
				@pointerdown.stop
				@click="toggleLook"
			>
				<FeatherIcon :name="look === 'side' ? 'columns' : 'layers'" class="h-3 w-3" />
			</button>
			<FeatherIcon v-if="!docked" name="move" class="h-3 w-3 flex-shrink-0 opacity-50" />
		</header>
		<div class="relative flex min-h-0 flex-1">
			<!-- The channel: stays underneath, dimmed and blurred, while a thread is open over it. -->
			<div
				class="flex min-w-0 flex-col"
				:class="side ? 'channel-chat__compact flex-none' : ['flex-1', { 'channel-chat__under': thread }]"
				:inert="thread && !side ? true : undefined"
			>
				<div ref="list" class="min-h-0 flex-1 space-y-1 overflow-y-auto py-1.5" :class="side ? 'pl-2 pr-3' : 'px-2'">
					<p v-if="!messages.length" class="opacity-70">{{ __("Nothing said here yet.") }}</p>
					<ChannelChatMessage
						v-for="m in messages"
						:key="m.name"
						:message="m"
						:me="me"
						:name-of="nameOf"
						clickable
						:open="thread?.root.name === m.name"
						:compact="side"
						@open="openThread(m)"
					/>
				</div>
				<form class="border-t border-white/15 p-1.5" @submit.prevent="submit">
					<input
						ref="input"
						v-model="draft"
						class="channel-chat__input"
						:placeholder="__('Say something to everyone here… (Enter)')"
						:title="__('Enter sends, Esc closes the chat')"
						data-testid="channel-chat-input"
						@keydown.esc.stop.prevent="close($event)"
					/>
				</form>
			</div>
			<!-- The open thread, over the channel. -->
			<Transition name="channel-thread">
			<div
				v-if="thread"
				class="flex flex-col"
				:class="side ? 'channel-chat__side min-w-0 flex-1' : 'channel-chat__thread absolute inset-0'"
				data-testid="channel-chat-thread"
				@click.self="!side && closeThread()"
			>
				<div class="flex flex-shrink-0 items-center gap-1.5 px-2.5 py-0.5 font-semibold" @click.self="!side && closeThread()">
					<FeatherIcon name="corner-down-right" class="h-3 w-3 flex-shrink-0 opacity-70" />
					<span class="min-w-0 flex-1 truncate opacity-80">{{ thread.messages.length === 1 ? __("1 reply") : __("{0} replies", [thread.messages.length]) }}</span>
					<button
						type="button"
						class="-mr-1 rounded p-0.5 hover:bg-white/15"
						:title="__('Close the thread')"
						data-testid="channel-chat-thread-close"
						@click="closeThread"
					>
						<FeatherIcon name="x" class="h-3 w-3" />
					</button>
				</div>
				<div ref="threadList" class="min-h-0 flex-1 space-y-1 overflow-y-auto px-2 py-1.5" @click.self="!side && closeThread()">
					<!-- The message answered, lifted above the rest. -->
					<div class="channel-chat__root">
						<ChannelChatMessage :message="thread.root" :me="me" :name-of="nameOf" />
					</div>
					<ChannelChatMessage v-for="m in thread.messages" :key="m.name" :message="m" :me="me" :name-of="nameOf" />
					<p v-if="thread.loading" class="opacity-70">{{ __("Loading…") }}</p>
					<p v-else-if="!thread.messages.length" class="opacity-70">{{ __("No replies yet.") }}</p>
				</div>
				<form class="border-t border-white/15 p-1.5" @submit.prevent="submitReply">
					<input
						ref="replyInput"
						v-model="replyDraft"
						class="channel-chat__input"
						:placeholder="__('Reply in the thread… (Enter)')"
						:title="__('Enter sends, Esc closes the chat')"
						data-testid="channel-chat-reply-input"
						@keydown.esc.stop.prevent="close($event)"
					/>
				</form>
			</div>
			</Transition>
		</div>
		<!-- Resize (#2414): the corner bottom right, like a window; remembered with the place. -->
		<span
			v-if="!docked"
			class="channel-chat__resize"
			:title="__('Drag to resize the chat')"
			data-testid="channel-chat-resize"
			@pointerdown="startResize"
		/>
	</section>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { FeatherIcon } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import ChannelChatMessage from "./ChannelChatMessage.vue"

const props = defineProps({
	messages: { type: Array, required: true },
	title: { type: String, default: "" },
	me: { type: String, required: true },
	sending: { type: Boolean, default: false },
	nameOf: { type: Function, required: true },
	onSend: { type: Function, required: true },
	/** The thread open beside the channel: { root, messages, loading }, or null. */
	thread: { type: Object, default: null },
	/** (text) => sent?: a reply in the open thread. */
	onReply: { type: Function, default: null },
	/** Goes up when the cursor should jump into this chat (walked into the space); 0: never. */
	focusToken: { type: Number, default: 0 },
	/** The space's colour (its area hue, #2414); the chat is tinted in it. */
	hue: { type: Number, default: null },
	/** In a meeting's column (a meeting space with a channel): fills it, no moving or resizing. */
	docked: { type: Boolean, default: false },
})

const PLACE_KEY = "phamos_ophice_channel_chat_place"
const SIZE_KEY = "phamos_ophice_channel_chat_size"
const DEFAULT_SIZE = { width: 320, height: 300 }
const MIN_SIZE = { width: 220, height: 150 }
const MARGIN = 4
const draft = ref("")
const replyDraft = ref("")
const list = ref(null)
const threadList = ref(null)
const input = ref(null)
const replyInput = ref(null)
// How a thread shows: "over" the channel (iMessage-like) or "side" by side; remembered here.
const LOOK_KEY = "phamos_ophice_channel_thread_look"
// Side by side the box grows by this much; the channel keeps a compact column of it.
const SIDE_GROWTH = 1.7
const look = ref(readLook())
function readLook() {
	try {
		return localStorage.getItem(LOOK_KEY) === "side" ? "side" : "over"
	} catch {
		return "over"
	}
}
function toggleLook() {
	look.value = look.value === "side" ? "over" : "side"
	try {
		localStorage.setItem(LOOK_KEY, look.value)
	} catch {
		// Not remembered: the next page starts with threads over the channel.
	}
}
const side = computed(() => Boolean(props.thread) && look.value === "side")

const box = ref(null)
const dragging = ref(false)
// { left, top } in px inside the map, once dragged; null: the corner bottom left.
const place = ref(readPlace())
const resizing = ref(false)
const size = ref(readSize())

function readSize() {
	try {
		const s = JSON.parse(localStorage.getItem(SIZE_KEY) || "null")
		return s && Number.isFinite(s.width) && Number.isFinite(s.height) ? s : { ...DEFAULT_SIZE }
	} catch {
		return { ...DEFAULT_SIZE }
	}
}

function readPlace() {
	try {
		const p = JSON.parse(localStorage.getItem(PLACE_KEY) || "null")
		return p && Number.isFinite(p.left) && Number.isFinite(p.top) ? p : null
	} catch {
		return null
	}
}

function clamp(left, top) {
	const el = box.value
	const parent = el?.offsetParent
	if (!parent) return { left, top }
	return {
		left: Math.max(MARGIN, Math.min(parent.clientWidth - el.offsetWidth - MARGIN, left)),
		top: Math.max(MARGIN, Math.min(parent.clientHeight - el.offsetHeight - MARGIN, top)),
	}
}

let grab = null
function startDrag(event) {
	if (event.button !== 0) return
	event.preventDefault()
	event.stopPropagation()
	grab = { x: event.clientX - box.value.offsetLeft, y: event.clientY - box.value.offsetTop }
	dragging.value = true
	window.addEventListener("pointermove", onDrag)
	window.addEventListener("pointerup", endDrag, { once: true })
}
function onDrag(event) {
	place.value = clamp(event.clientX - grab.x, event.clientY - grab.y)
}
function endDrag() {
	dragging.value = false
	window.removeEventListener("pointermove", onDrag)
	if (place.value) localStorage.setItem(PLACE_KEY, JSON.stringify(place.value))
}
// Resize by the corner: the top left stays where it is; not past the map's edges.
let resizeFrom = null
function startResize(event) {
	if (event.button !== 0) return
	event.preventDefault()
	event.stopPropagation()
	const el = box.value
	// From the corner default (bottom: 56px) to a fixed top left, so growing goes down and right.
	if (!place.value) place.value = { left: el.offsetLeft, top: el.offsetTop }
	resizeFrom = { x: event.clientX, y: event.clientY, width: el.offsetWidth, height: el.offsetHeight }
	resizing.value = true
	window.addEventListener("pointermove", onResize)
	window.addEventListener("pointerup", endResize, { once: true })
}
function onResize(event) {
	const parent = box.value?.offsetParent
	const maxW = parent ? parent.clientWidth - place.value.left - MARGIN : Infinity
	const maxH = parent ? parent.clientHeight - place.value.top - MARGIN : Infinity
	size.value = {
		width: Math.round(Math.max(MIN_SIZE.width, Math.min(maxW, resizeFrom.width + event.clientX - resizeFrom.x))),
		height: Math.round(Math.max(MIN_SIZE.height, Math.min(maxH, resizeFrom.height + event.clientY - resizeFrom.y))),
	}
}
function endResize() {
	resizing.value = false
	window.removeEventListener("pointermove", onResize)
	localStorage.setItem(SIZE_KEY, JSON.stringify(size.value))
	localStorage.setItem(PLACE_KEY, JSON.stringify(place.value))
	toBottom()
}
// The map got smaller (window, sidebars): keep the chat on it, as Phriend stays in the window.
function keepInView() {
	if (place.value) place.value = clamp(place.value.left, place.value.top)
}
onMounted(() => {
	keepInView()
	window.addEventListener("resize", keepInView)
})
onBeforeUnmount(() => {
	window.removeEventListener("resize", keepInView)
	window.removeEventListener("pointermove", onDrag)
	window.removeEventListener("pointermove", onResize)
})

// Sending keeps the cursor in the field (#2414), so the conversation can go on.
// Esc closes the chat (PM, 2026-12-19); the keys go back to the map. Docked in a meeting it only
// leaves the field (the meeting has its own Esc).
const emit = defineEmits(["close", "open-thread", "close-thread"])
function close(event) {
	event.target.blur()
	if (!props.docked) emit("close")
}

function focus(field) {
	nextTick(() => field.value?.focus({ preventScroll: true }))
}
// A click on a message: its thread opens beside the channel, the cursor goes into its reply field.
function openThread(message) {
	if (props.thread?.root.name === message.name) return focus(replyInput)
	emit("open-thread", message)
	focus(replyInput)
}
function closeThread() {
	emit("close-thread")
	focus(input)
}

async function submit() {
	if (props.sending) return
	if (await props.onSend(draft.value)) draft.value = ""
	focus(input)
}

async function submitReply() {
	if (props.sending || !props.onReply) return
	if (await props.onReply(replyDraft.value)) replyDraft.value = ""
	focus(replyInput)
}

function toBottom() {
	nextTick(() => list.value && (list.value.scrollTop = list.value.scrollHeight))
}
function threadToBottom() {
	nextTick(() => threadList.value && (threadList.value.scrollTop = threadList.value.scrollHeight))
}
watch(() => [props.messages.length, props.title], toBottom, { immediate: true })
watch(() => [props.thread?.root.name, props.thread?.messages.length, props.thread?.loading], threadToBottom)
// Wider side by side: keep the box on the map; the answered message stays in view in its column.
watch(side, (now) => {
	nextTick(keepInView)
	if (now) nextTick(() => list.value?.querySelector(".channel-msg--open")?.scrollIntoView({ block: "nearest" }))
})
watch(
	() => props.focusToken,
	(token) => token && focus(input)
)
</script>

<style scoped>
/* Tinted in the space's colour (#2414), dark enough for white text, still see-through. */
.channel-chat {
	background: hsl(var(--area-h) 45% 16% / 0.62);
	border: 1px solid hsl(var(--area-h) 55% 55% / 0.45);
	backdrop-filter: blur(2px);
	text-shadow: 0 1px 1px rgba(0, 0, 0, 0.6);
}
.channel-chat--dragging {
	opacity: 0.85;
}
.channel-chat__handle {
	cursor: grab;
}
.channel-chat--dragging .channel-chat__handle {
	cursor: grabbing;
}
.channel-chat__resize {
	position: absolute;
	right: 0;
	bottom: 0;
	width: 14px;
	height: 14px;
	cursor: nwse-resize;
	background: linear-gradient(135deg, transparent 50%, rgba(255, 255, 255, 0.45) 50%, rgba(255, 255, 255, 0.45) 60%, transparent 60%, transparent 70%, rgba(255, 255, 255, 0.45) 70%, rgba(255, 255, 255, 0.45) 80%, transparent 80%);
	border-bottom-right-radius: 0.5rem;
}
.channel-chat__input {
	width: 100%;
	border-radius: 0.25rem;
	background: rgba(0, 0, 0, 0.3);
	padding: 0.25rem 0.5rem;
	font-size: 0.75rem;
	color: #fff;
	outline: none;
}
.channel-chat__input::placeholder {
	color: rgba(255, 255, 255, 0.5);
}
.channel-chat__input:focus {
	background: rgba(0, 0, 0, 0.5);
}
/* A thread open: the channel stays underneath, out of focus (as iMessage behind an answer). */
.channel-chat__under {
	filter: blur(3px);
	opacity: 0.45;
	pointer-events: none;
}
.channel-chat__thread {
	background: hsl(var(--area-h) 45% 10% / 0.45);
}
/* Side by side: the channel as a compact column, the thread edged in the colour that marks the
   message it belongs to. */
.channel-chat__compact {
	width: 38%;
}
.channel-chat__side {
	border-left: 2px solid hsl(var(--area-h) 85% 72%);
	background: hsl(var(--area-h) 45% 12% / 0.35);
}
/* The message answered, lifted above the rest. */
.channel-chat__root {
	padding-bottom: 0.5rem;
	margin-bottom: 0.25rem;
	filter: drop-shadow(0 4px 10px rgba(0, 0, 0, 0.5));
}
.channel-thread-enter-active,
.channel-thread-leave-active {
	transition: opacity 0.15s ease, transform 0.15s ease;
}
.channel-thread-enter-from,
.channel-thread-leave-to {
	opacity: 0;
	transform: scale(0.97);
}
@media (prefers-reduced-motion: reduce) {
	.channel-thread-enter-active,
	.channel-thread-leave-active {
		transition: none;
	}
}
</style>
