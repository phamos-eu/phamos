<template>
	<!--
		The chat of the channel space I stand in, or of the people selected (#2467): compact and see-through over the map, my messages
		on the right, the others' on the left in their colour. Dragged by its top strip, like Phriend;
		the place is remembered in this browser. In a meeting's column it sits docked.
		A click on a message unfolds its thread in place (PM, 2026-12-20): one stays in the same chat,
		only that message is lifted. The others shrink to the left, faded; the message and its replies
		sit together in one card, a little to the right, in the colour of the message clicked. The one
		input then answers in the thread. Back to the channel: a click on the message again, a click
		anywhere outside the card, or Esc.
	-->
	<section
		ref="box"
		class="channel-chat pointer-events-auto flex flex-col rounded-lg text-xs text-white"
		:class="[
			docked ? 'relative min-h-0 w-full' : ['absolute', { 'channel-chat--dragging': dragging || resizing }],
			{ 'channel-chat--solid': solid },
		]"
		:style="
			docked
				? { '--area-h': hue ?? 210 }
				: {
						...(place
							? { left: `${place.left}px`, top: `${place.top}px` }
							: corner === 'right'
								? { right: '12px', bottom: '56px' }
								: { left: '12px', bottom: '56px' }),
						width: `${size.width}px`,
						height: `${size.height}px`,
						'--area-h': hue ?? 210,
						zIndex: 'var(--ophice-z-cards, 30)',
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
			<span v-if="people.length" class="flex flex-shrink-0 -space-x-1" data-testid="channel-chat-people">
				<span v-for="person in people.slice(0, 4)" :key="person.user" class="rounded-full ring-1 ring-white/40">
					<UserAvatar :name="person.user" :label="person.full_name" :image="person.user_image" size="xs" />
				</span>
			</span>
			<FeatherIcon v-else name="message-circle" class="h-3 w-3 flex-shrink-0" />
			<span class="min-w-0 flex-1 truncate">{{ title }}</span>
			<!-- Files, search and the rest stay in Raven (#2467). -->
			<a
				v-if="ravenUrl"
				:href="ravenUrl"
				target="_blank"
				rel="noopener"
				class="flex-shrink-0 rounded p-0.5 font-normal hover:bg-white/15"
				:title="__('Open in Raven')"
				data-testid="channel-chat-raven"
				@pointerdown.stop
			>
				<FeatherIcon name="external-link" class="h-3 w-3" />
			</a>
			<FeatherIcon v-if="!docked" name="move" class="h-3 w-3 flex-shrink-0 opacity-50" />
			<button
				v-if="closable"
				type="button"
				class="flex-shrink-0 rounded p-0.5 hover:bg-white/15"
				:title="__('Close the chat (Esc)')"
				data-testid="channel-chat-close"
				@pointerdown.stop
				@click="emit('close')"
			>
				<FeatherIcon name="x" class="h-3 w-3" />
			</button>
		</header>
		<div ref="list" class="min-h-0 flex-1 space-y-1 overflow-y-auto px-2 py-1.5" @pointerdown="openAtPress = Boolean(thread)" @click="onListClick">
			<p v-if="!messages.length" class="opacity-70">{{ __("Nothing said here yet.") }}</p>
			<template v-for="m in messages" :key="m.name">
				<!-- The unfolded thread: the message on top (a click folds it again) and its replies, in one
				     card a little to the right, in the colour of the message clicked. -->
				<div
					v-if="thread?.root.name === m.name"
					ref="frame"
					class="channel-chat__frame"
					:style="{ '--thread-h': threadHue }"
					data-testid="channel-chat-thread"
				>
					<div class="channel-chat__frame-head">
						<ChannelChatMessage :message="m" :me="me" :name-of="nameOf" clickable closes @open="closeThread" />
					</div>
					<div class="channel-chat__replies space-y-1">
						<ChannelChatMessage v-for="r in thread.messages" :key="r.name" :message="r" :me="me" :name-of="nameOf" />
						<p v-if="thread.loading" class="opacity-70">{{ __("Loading…") }}</p>
						<p v-else-if="!thread.messages.length" class="opacity-70">{{ __("No replies yet. Write the first one below.") }}</p>
					</div>
				</div>
				<!-- Every other message: folded aside while a thread is open (a click there folds it). -->
				<ChannelChatMessage
					v-else
					:message="m"
					:me="me"
					:name-of="nameOf"
					:clickable="!thread"
					:compact="Boolean(thread)"
					@open="openThread(m)"
				/>
			</template>
		</div>
		<form class="border-t border-white/15 p-1.5" :style="thread ? { '--thread-h': threadHue } : null" @submit.prevent="submit">
			<!-- While a thread is unfolded the input answers there; this says so, and folds it. -->
			<div v-if="thread" class="channel-chat__replying mb-1 flex items-center gap-1 px-1 text-[10px]">
				<FeatherIcon name="corner-down-right" class="h-3 w-3 flex-shrink-0" />
				<span class="min-w-0 flex-1 truncate">
					{{ __("Replying to {0}", [thread.root.full_name || nameOf(thread.root.owner)]) }}
				</span>
				<span class="opacity-60">{{ __("Esc: back") }}</span>
				<button
					type="button"
					class="rounded p-0.5 hover:bg-white/15"
					:title="__('Fold the thread')"
					data-testid="channel-chat-thread-close"
					@click="closeThread"
				>
					<FeatherIcon name="x" class="h-3 w-3" />
				</button>
			</div>
			<input
				ref="input"
				v-model="draft"
				class="channel-chat__input"
				:class="{ 'channel-chat__input--thread': thread }"
				:placeholder="thread ? __('Reply in the thread… (Enter)') : placeholder || __('Say something to everyone here… (Enter)')"
				:title="thread ? __('Enter sends, Esc goes back to the channel') : __('Enter sends, Esc closes the chat')"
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
import ChannelChatMessage from "@spa/components/ChannelChatMessage.vue"
import { ringHue } from "@spa/utils/channelChat.js"
import UserAvatar from "@spa/components/UserAvatar.vue"

const props = defineProps({
	messages: { type: Array, required: true },
	title: { type: String, default: "" },
	me: { type: String, required: true },
	sending: { type: Boolean, default: false },
	nameOf: { type: Function, required: true },
	onSend: { type: Function, required: true },
	/** The thread unfolded under its message: { root, messages, loading }, or null. */
	thread: { type: Object, default: null },
	/** (text) => sent?: a reply in the open thread. */
	onReply: { type: Function, default: null },
	/** Goes up when the cursor should jump into this chat (walked into the space); 0: never. */
	focusToken: { type: Number, default: 0 },
	/** The space's colour (its area hue, #2414); the chat is tinted in it. */
	hue: { type: Number, default: null },
	/** In a meeting's column (a meeting space with a channel): fills it, no moving or resizing. */
	docked: { type: Boolean, default: false },
	/** Not over the map (the cockpits' Chat page): an opaque background, the same in light and dark mode. */
	solid: { type: Boolean, default: false },
	/** The input's hint outside a thread (default: to everyone here). */
	placeholder: { type: String, default: "" },
	/** The chat's people, shown as avatars in the top strip (a chat of the people selected). */
	people: { type: Array, default: () => [] },
	/** The channel in Raven: "Open in Raven" in the top strip. */
	ravenUrl: { type: String, default: "" },
	/** A × in the top strip (Esc closes it anyway). */
	closable: { type: Boolean, default: false },
	/** Where it sits before it is dragged: the corner bottom left or bottom right. */
	corner: { type: String, default: "left" },
	/** Its own remembered place and size, so two chats do not sit on top of each other. */
	storageKey: { type: String, default: "channel_chat" },
})

const PLACE_KEY = `phamos_ophice_${props.storageKey}_place`
const SIZE_KEY = `phamos_ophice_${props.storageKey}_size`
const DEFAULT_SIZE = { width: 320, height: 300 }
const MIN_SIZE = { width: 220, height: 150 }
const MARGIN = 4
const draft = ref("")
const list = ref(null)
const input = ref(null)
// The unfolded thread's card (a ref inside v-for comes as a list).
const frame = ref([])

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
	// In a thread, Esc goes back to the channel and the cursor stays (PM, 2026-12-20).
	if (props.thread) return closeThread()
	event.target.blur()
	if (!props.docked) emit("close")
}

function focus() {
	nextTick(() => input.value?.focus({ preventScroll: true }))
}
// A click on a message unfolds its thread in place.
function openThread(message) {
	emit("open-thread", message)
	focus()
}
// While a thread is open, a click anywhere outside its card folds it again. Only a click that
// began with a thread open: the click that opens one redraws the list before it gets here (Vue
// renders between a real click's handlers), and must not fold it at once.
let openAtPress = false
function onListClick(event) {
	if (openAtPress && props.thread && !event.target.closest?.(".channel-chat__frame")) closeThread()
	openAtPress = false
}
// The thread takes the colour of the message clicked: mine blue, the others' their own.
const MY_HUE = 221
const threadHue = computed(() => {
	const root = props.thread?.root
	if (!root) return MY_HUE
	return root.owner === props.me ? MY_HUE : ringHue(root.owner)
})
function closeThread() {
	emit("close-thread")
	focus()
}

// One input: in the thread while one is unfolded, else in the channel.
// The field empties at once (speed, PM 2026-12-22); a send that fails puts the text back, unless
// something new was typed meanwhile.
async function submit() {
	const text = draft.value
	if (!text.trim()) return
	const send = props.thread && props.onReply ? props.onReply : props.onSend
	draft.value = ""
	focus()
	if (!(await send(text)) && !draft.value) draft.value = text
}

function toBottom() {
	nextTick(() => list.value && (list.value.scrollTop = list.value.scrollHeight))
}
// New channel messages scroll down, unless a thread is unfolded: then the place stays.
watch(() => [props.messages.length, props.title], () => !props.thread && toBottom(), { immediate: true })
// Unfolding: the message moves to the top of the view, its replies below; a new reply stays in view.
watch(
	() => props.thread?.root.name,
	(name, before) => {
		if (name) nextTick(() => frame.value?.[0]?.scrollIntoView({ block: "start", behavior: "smooth" }))
		else if (before) toBottom()
	}
)
watch(
	() => [props.thread?.messages.length, props.thread?.loading],
	() => nextTick(() => frame.value?.[0]?.scrollIntoView({ block: "nearest" }))
)
watch(
	() => props.focusToken,
	(token) => token && focus()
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
/* Off the map (the cockpits): nothing shows through, so the page behind cannot wash it out. */
.channel-chat--solid {
	background: hsl(var(--area-h) 30% 14%);
	border-color: hsl(var(--area-h) 40% 30%);
	backdrop-filter: none;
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
	/* As round as the bubbles and the window (rounded-lg: 12px in this design). */
	border-radius: 0.75rem;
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
/* Answering in a thread: the input wears the thread card's colour, so it is clear where it goes. */
.channel-chat__input--thread {
	box-shadow: inset 0 0 0 1.5px hsl(var(--thread-h) 80% 70%);
}
/* The unfolded thread: one card a little to the right, the message and its replies together,
   in the colour of the message clicked. */
.channel-chat__frame {
	margin: 0.375rem 0 0.375rem 1rem;
	border: 1.5px solid hsl(var(--thread-h) 80% 70%);
	border-radius: 0.75rem;
	background: hsl(var(--thread-h) 45% 20% / 0.85);
	box-shadow: 0 6px 18px rgba(0, 0, 0, 0.45);
}
/* The message answered stays on top while one scrolls through its replies (PM, 2026-12-20), so
   the context is never out of sight; it leaves only with the whole card. Solid, so the replies
   slide underneath. (No overflow: hidden on the card: it would stop the sticking.) */
.channel-chat__frame-head {
	position: sticky;
	top: -0.375rem;
	z-index: 1;
	padding: 0.375rem;
	background: hsl(var(--thread-h) 42% 27%);
	border-bottom: 1px solid hsl(var(--thread-h) 80% 70% / 0.5);
	border-radius: 0.65rem 0.65rem 0 0;
}
/* The replies, indented under the message they answer. */
.channel-chat__replies {
	margin: 0.375rem 0.375rem 0.375rem 0.875rem;
	padding-left: 0.5rem;
	border-left: 2px solid hsl(var(--thread-h) 80% 70% / 0.6);
}
.channel-chat__replying {
	color: hsl(var(--thread-h) 80% 80%);
}
</style>
