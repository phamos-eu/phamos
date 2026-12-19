<template>
	<!--
		The chat of the channel space I stand in: compact and see-through over the map, my messages
		on the right, the others' on the left in their colour. Dragged by its top strip, like Phriend;
		the place is remembered in this browser. In a meeting's column it sits docked.
		A message's "Reply" opens its thread here, in the same box; the arrow goes back.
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
						width: `${size.width}px`,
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
			<button
				v-if="thread"
				type="button"
				class="-ml-1 rounded p-0.5 hover:bg-white/15"
				:title="__('Back to the channel')"
				data-testid="channel-chat-back"
				@pointerdown.stop
				@click="backToChannel"
			>
				<FeatherIcon name="arrow-left" class="h-3 w-3" />
			</button>
			<FeatherIcon v-else name="message-circle" class="h-3 w-3 flex-shrink-0" />
			<span class="min-w-0 flex-1 truncate">{{ thread ? __("Thread") : title }}</span>
			<FeatherIcon v-if="!docked" name="move" class="h-3 w-3 flex-shrink-0 opacity-50" />
		</header>
		<div ref="list" class="channel-chat__list min-h-0 flex-1 space-y-1 overflow-y-auto px-2 py-1.5">
			<p v-if="!shown.length && !thread" class="opacity-70">{{ __("Nothing said here yet.") }}</p>
			<div
				v-for="(m, i) in shown"
				:key="m.name"
				class="group flex flex-col"
				:class="[m.owner === me ? 'items-end' : 'items-start', { 'channel-chat__root': thread && i === 0 }]"
			>
				<div
					class="channel-chat__msg max-w-[85%] rounded-lg px-2 py-1 leading-snug"
					:class="m.owner === me ? 'channel-chat__msg--mine' : ''"
					:style="m.owner === me ? null : { '--hue': ringHue(m.owner) }"
				>
					<div class="flex items-baseline gap-1.5" :class="{ 'justify-end': m.owner === me }">
						<span v-if="m.owner !== me" class="channel-chat__name font-semibold">{{ m.full_name || nameOf(m.owner) }}</span>
						<span class="text-[10px] opacity-60">{{ time(m) }}</span>
					</div>
					<div class="whitespace-pre-wrap break-words">{{ m.text }}</div>
				</div>
				<!-- A thread on a message, as in Raven: its replies, or a reply link on hover. -->
				<button
					v-if="!thread && (m.replies || 0) > 0"
					type="button"
					class="channel-chat__thread-link mt-0.5 px-1 text-[10px] font-semibold"
					data-testid="channel-chat-replies"
					@click="openThread(m)"
				>
					{{ m.replies === 1 ? __("1 reply") : __("{0} replies", [m.replies]) }}
				</button>
				<button
					v-else-if="!thread"
					type="button"
					class="channel-chat__thread-link mt-0.5 px-1 text-[10px] opacity-0 focus:opacity-100 group-hover:opacity-100"
					data-testid="channel-chat-reply"
					@click="openThread(m)"
				>
					{{ __("Reply") }}
				</button>
			</div>
			<p v-if="thread?.loading" class="opacity-70">{{ __("Loading…") }}</p>
			<p v-else-if="thread && !thread.messages.length" class="opacity-70">{{ __("No replies yet.") }}</p>
		</div>
		<form class="border-t border-white/15 p-1.5" @submit.prevent="submit">
			<input
				ref="input"
				v-model="draft"
				class="w-full rounded bg-black/30 px-2 py-1 text-xs text-white placeholder-white/50 outline-none focus:bg-black/50"
				:placeholder="thread ? __('Reply in the thread… (Enter)') : __('Say something to everyone here… (Enter)')"
				:title="__('Enter sends, Esc closes the chat')"
				data-testid="channel-chat-input"
				@keydown.esc.stop.prevent="close($event)"
			/>
		</form>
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
import { ringHue } from "../utils/ophiceColor.js"
import { messageTime } from "../composables/useChannelSpaces.js"

const props = defineProps({
	messages: { type: Array, required: true },
	title: { type: String, default: "" },
	me: { type: String, required: true },
	sending: { type: Boolean, default: false },
	nameOf: { type: Function, required: true },
	onSend: { type: Function, required: true },
	/** The open thread of this chat: { root, messages, loading }, or null for the channel. */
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
const list = ref(null)
const input = ref(null)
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

function time(m) {
	const t = messageTime(m)
	return Number.isNaN(t) ? "" : new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
}

// Sending keeps the cursor in the field (#2414), so the conversation can go on.
// Esc closes the chat (PM, 2026-12-19); the keys go back to the map. Docked in a meeting it only
// leaves the field (the meeting has its own Esc).
const emit = defineEmits(["close", "open-thread", "close-thread"])
function close(event) {
	event.target.blur()
	if (!props.docked) emit("close")
}

// In a thread: the message it hangs on first, then the replies.
const shown = computed(() => (props.thread ? [props.thread.root, ...props.thread.messages] : props.messages))
function focusInput() {
	nextTick(() => input.value?.focus({ preventScroll: true }))
}
function openThread(message) {
	emit("open-thread", message)
	focusInput()
}
function backToChannel() {
	emit("close-thread")
	focusInput()
}

async function submit() {
	if (props.sending) return
	const sent = await (props.thread && props.onReply ? props.onReply(draft.value) : props.onSend(draft.value))
	if (sent) draft.value = ""
	nextTick(() => input.value?.focus({ preventScroll: true }))
}

function toBottom() {
	nextTick(() => list.value && (list.value.scrollTop = list.value.scrollHeight))
}
watch(() => [shown.value.length, props.title, props.thread?.root.name], toBottom, { immediate: true })
watch(
	() => props.focusToken,
	(token) => token && nextTick(() => input.value?.focus({ preventScroll: true }))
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
/* Others: a light tint of their colour, the name in it (as their ring on the map). */
.channel-chat__msg {
	background: hsl(var(--hue, 210) 60% 40% / 0.35);
}
.channel-chat__name {
	color: hsl(var(--hue, 210) 80% 75%);
}
.channel-chat__msg--mine {
	background: rgba(37, 99, 235, 0.55);
}
.channel-chat__thread-link {
	color: hsl(var(--area-h) 80% 80%);
}
.channel-chat__thread-link:hover {
	text-decoration: underline;
}
/* In a thread, the message it hangs on, set apart from the replies. */
.channel-chat__root {
	padding-bottom: 0.375rem;
	margin-bottom: 0.25rem;
	border-bottom: 1px solid rgba(255, 255, 255, 0.15);
}
</style>
