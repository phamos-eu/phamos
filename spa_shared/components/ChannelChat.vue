<template>
	<!--
		The chat of the channel space I stand in, or of the people selected (#2467): see-through over the
		map in the space's colour, my messages on the right, the others' on the left in their colour.
		Over the map it is a window like the cockpit chat's "Chats with …" (PM, 2026-12-23): the people on
		the left (when it is wide enough), on the right a top bar and the chat in its own frame. Dragged
		by its top, resized at its edges and corners; both are remembered in this browser. In a meeting's
		column or a cockpit's page it sits docked: only the chat.
		A click on a message unfolds its thread in place (PM, 2026-12-20): one stays in the same chat,
		only that message is lifted. The others shrink to the left, faded; the message and its replies
		sit together in one card, a little to the right, in the colour of the message clicked. The one
		input then answers in the thread. Back to the channel: a click on the message again, a click
		anywhere outside the card, or Esc.
	-->
	<section
		ref="box"
		class="channel-chat pointer-events-auto flex text-xs text-white"
		:class="[
			docked
				? 'relative min-h-0 w-full flex-col rounded-lg'
				: ['channel-chat--window absolute rounded-xl shadow-2xl', { 'channel-chat--dragging': dragging || resizing }],
			{ 'channel-chat--solid': solid },
		]"
		:style="
			docked
				? { '--area-h': hue ?? 210 }
				: {
						...windowBox,
						'--area-h': hue ?? 210,
						zIndex: 'var(--ophice-z-cards, 30)',
					}
		"
		data-no-pan
		data-testid="channel-chat"
	>
		<template v-if="!docked">
			<WindowEdges @start="startResize" />
			<!-- Who is here: a click does what a click on their chip on the map does. -->
			<aside
				v-if="people.length"
				class="channel-chat__people w-40 flex-shrink-0 flex-col border-r border-white/15 p-2"
				:aria-label="peopleLabel"
				data-testid="channel-chat-people"
			>
				<p class="channel-chat__handle px-1.5 pb-2 font-medium opacity-70" @pointerdown="startDrag">{{ peopleLabel }} ({{ people.length }})</p>
				<ul class="min-h-0 flex-1 space-y-0.5 overflow-y-auto">
					<li v-for="person in people" :key="person.user">
						<button
							type="button"
							class="flex w-full items-center gap-2 rounded-lg px-1.5 py-1.5 text-left hover:bg-white/10 disabled:cursor-default disabled:hover:bg-transparent"
							:disabled="person.user === me"
							data-testid="channel-chat-person"
							@click="emit('pick', person, $event)"
						>
							<PersonChip :person="person" :me="me" />
							<span class="min-w-0 flex-1 truncate text-sm">
								{{ person.full_name }}<span v-if="person.user === me" class="opacity-60"> ({{ __("you") }})</span>
							</span>
						</button>
					</li>
				</ul>
			</aside>
		</template>
		<div class="flex min-h-0 min-w-0 flex-1 flex-col" :class="{ 'gap-1.5 p-2': !docked }">
			<div
				v-if="!docked"
				class="channel-chat__handle flex flex-shrink-0 select-none items-center gap-1"
				:title="__('Drag to move the chat')"
				data-testid="channel-chat-bar"
				@pointerdown="startDrag"
			>
				<FeatherIcon name="move" class="ml-1 h-3 w-3 opacity-50" />
				<span class="flex-1" />
				<!-- Files, search and the rest stay in Raven (#2467). -->
				<a
					v-if="ravenUrl"
					:href="ravenUrl"
					target="_blank"
					rel="noopener"
					class="rounded p-1 opacity-70 hover:bg-white/15 hover:opacity-100"
					:title="__('Open in Raven')"
					data-testid="channel-chat-raven"
				>
					<FeatherIcon name="external-link" class="h-3.5 w-3.5" />
				</a>
				<button
					type="button"
					class="rounded p-1 opacity-70 hover:bg-white/15 hover:opacity-100"
					:title="__('Close the chat (Esc)')"
					data-testid="channel-chat-close"
					@click="emit('close')"
				>
					<FeatherIcon name="x" class="h-4 w-4" />
				</button>
			</div>
			<div class="flex min-h-0 flex-1 flex-col" :class="{ 'channel-chat__panel rounded-lg border': !docked }">
				<header class="flex flex-shrink-0 select-none items-center gap-1.5 border-b border-white/15 px-2.5 py-1 font-semibold">
					<FeatherIcon name="message-circle" class="h-3 w-3 flex-shrink-0" />
					<span class="min-w-0 flex-1 truncate">{{ title }}</span>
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
								<ChannelChatMessage
									:message="m"
									:me="me"
									:name-of="nameOf"
									clickable
									closes
									:actions="Boolean(onReact)"
									@open="closeThread"
									@react="(emoji) => onReact(m, emoji)"
								/>
							</div>
							<div class="channel-chat__replies space-y-1">
								<ChannelChatMessage
									v-for="r in thread.messages"
									:key="r.name"
									:message="r"
									:me="me"
									:name-of="nameOf"
									:actions="Boolean(onReact)"
									@react="(emoji) => onReact(r, emoji)"
								/>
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
							:actions="Boolean(onReact)"
							:quotable="canQuote"
							@open="openThread(m)"
							@react="(emoji) => onReact(m, emoji)"
							@quote="quote(m)"
						/>
					</template>
				</div>
				<form class="relative border-t border-white/15 p-1.5" :style="thread ? { '--thread-h': threadHue } : null" @submit.prevent="submit">
					<!-- "@" opens the people in the chat (#2476): ↑↓ choose, Enter or Tab picks, Esc closes. -->
					<ul
						v-if="choices.length"
						class="channel-chat__menu absolute bottom-full left-1.5 mb-1 w-56 overflow-hidden rounded-lg py-1"
						role="listbox"
						data-testid="channel-chat-mentions"
					>
						<li v-for="(p, i) in choices" :key="p.user" role="option" :aria-selected="i === choiceIndex">
							<button
								type="button"
								class="flex w-full items-center gap-2 px-2 py-1 text-left"
								:class="{ 'bg-white/15': i === choiceIndex }"
								data-testid="channel-chat-mention"
								@mousedown.prevent="pick(p)"
							>
								<span class="truncate">{{ p.full_name || p.user }}</span>
							</button>
						</li>
					</ul>
					<!-- The emoji menu (#2476): one click puts the emoji in at the cursor and closes it. -->
					<div
						v-if="emojiOpen"
						ref="emojiBox"
						class="channel-chat__menu absolute bottom-full right-1.5 mb-1 w-64 rounded-lg p-1.5"
						data-testid="channel-chat-emoji-menu"
					>
						<div v-for="group in emojiGroups" :key="group.label" class="flex flex-wrap">
							<button
								v-for="emoji in group.emoji"
								:key="emoji"
								type="button"
								class="channel-chat__emoji"
								data-testid="channel-chat-emoji"
								@mousedown.prevent="addEmoji(emoji)"
							>
								{{ emoji }}
							</button>
						</div>
					</div>
					<!-- Quoting a message (#2476): the reply goes to the channel with its quote; Esc drops it. -->
					<div v-if="quoting && !thread" class="channel-chat__quoting mb-1 flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px]" data-testid="channel-chat-quoting">
						<FeatherIcon name="corner-up-left" class="h-3 w-3 flex-shrink-0" />
						<span class="min-w-0 flex-1 truncate">
							<span class="font-semibold">{{ quoting.full_name || nameOf(quoting.owner) }}:</span> {{ quoting.text }}
						</span>
						<button type="button" class="rounded p-0.5 hover:bg-white/15" :title="__('Drop the quote')" data-testid="channel-chat-quoting-close" @click="dropQuote">
							<FeatherIcon name="x" class="h-3 w-3" />
						</button>
					</div>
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
					<div class="relative">
						<input
							ref="input"
							v-model="draft"
							class="channel-chat__input"
							:class="{ 'channel-chat__input--thread': thread, 'pr-7': emojiMenu }"
							:placeholder="thread ? __('Reply in the thread… (Enter)') : placeholder || __('Say something to everyone here… (Enter)')"
							:title="thread ? __('Enter sends, Esc goes back to the channel') : __('Enter sends, Esc closes the chat')"
							data-testid="channel-chat-input"
							@input="findMention"
							@click="findMention"
							@keydown="onKey"
							@keydown.esc.stop.prevent="close($event)"
							@blur="mention = null"
						/>
						<button
							v-if="emojiMenu"
							ref="emojiButton"
							type="button"
							class="absolute right-1 top-1/2 -translate-y-1/2 rounded px-0.5 text-sm leading-none opacity-70 hover:opacity-100"
							:title="__('Emoji')"
							data-testid="channel-chat-emoji-button"
							@mousedown.prevent="emojiOpen = !emojiOpen"
						>
							🙂
						</button>
					</div>
				</form>
			</div>
		</div>
	</section>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { FeatherIcon } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import ChannelChatMessage from "@spa/components/ChannelChatMessage.vue"
import { ringHue } from "@spa/utils/channelChat.js"
import { EMOJI_GROUPS, insertAt, insertMention, mentionAt, mentionChoices, mentionsIn } from "@spa/utils/chatExtras.js"
import PersonChip from "@spa/components/PersonChip.vue"
import WindowEdges from "@spa/components/WindowEdges.vue"
import { resizedBox } from "@spa/utils/windowBox.js"

const props = defineProps({
	messages: { type: Array, required: true },
	title: { type: String, default: "" },
	me: { type: String, required: true },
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
	/** Window only: the people listed on the left, as PersonChip shows them. */
	people: { type: Array, default: () => [] },
	/** Window only: what the list of people is, e.g. "Here now". */
	peopleLabel: { type: String, default: "" },
	/** Window only: the channel in Raven, "Open in Raven" in the top bar. */
	ravenUrl: { type: String, default: "" },
	/** Where it sits before it is dragged: the corner bottom left or bottom right. */
	corner: { type: String, default: "left" },
	/** Window only: px at the map's right edge that something else covers (the toolbar): it stays off them. */
	coveredRight: { type: Number, default: 0 },
	/** Its own remembered place and size, so two chats do not sit on top of each other. */
	storageKey: { type: String, default: "channel_chat" },
	/** (message, emoji): reactions on (#2476); null: none shown as clickable, no hover bar. */
	onReact: { type: Function, default: null },
	/** The hover bar quotes a message in a reply: onSend then gets { reply_to, quote } (#2476). */
	canQuote: { type: Boolean, default: false },
	/** Who "@" offers (people in the chat, { user, full_name }); empty: no mentions (#2476). */
	mentionables: { type: Array, default: () => [] },
	/** A button in the input opens the emoji menu (#2476). */
	emojiMenu: { type: Boolean, default: false },
})

const PLACE_KEY = `phamos_ophice_${props.storageKey}_place`
// Not the "_size" of the small box before the window: it had no room for the people.
const SIZE_KEY = `phamos_ophice_${props.storageKey}_window_size`
const DEFAULT_SIZE = { width: 520, height: 340 }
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

// Where the window is drawn: as placed, but on the map and beside the toolbar, whatever the size of
// the browser window now. What is remembered stays, for when there is room again.
const windowBox = computed(() => {
	const room = `100% - ${props.coveredRight}px - ${2 * MARGIN}px`
	const width = `min(${size.value.width}px, max(${MIN_SIZE.width}px, ${room}))`
	const height = `min(${size.value.height}px, 100% - ${2 * MARGIN}px)`
	const box = { width, height }
	if (!place.value) return { ...box, bottom: "56px", ...(props.corner === "right" ? { right: `${Math.max(12, props.coveredRight + MARGIN)}px` } : { left: "12px" }) }
	return {
		...box,
		left: `max(${MARGIN}px, min(${place.value.left}px, 100% - ${props.coveredRight + MARGIN}px - ${width}))`,
		top: `max(${MARGIN}px, min(${place.value.top}px, 100% - ${MARGIN}px - ${height}))`,
	}
})

function clamp(left, top) {
	const el = box.value
	const parent = el?.offsetParent
	if (!parent) return { left, top }
	return {
		left: Math.max(MARGIN, Math.min(parent.clientWidth - props.coveredRight - el.offsetWidth - MARGIN, left)),
		top: Math.max(MARGIN, Math.min(parent.clientHeight - el.offsetHeight - MARGIN, top)),
	}
}

let grab = null
function startDrag(event) {
	if (event.button !== 0 || event.target.closest("a, button")) return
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
// Resize at an edge or corner: the opposite side stays where it is; not past the map's edges.
let resizeFrom = null
function startResize(event, edge) {
	if (event.button !== 0) return
	event.stopPropagation()
	const el = box.value
	const from = { left: el.offsetLeft, top: el.offsetTop, width: el.offsetWidth, height: el.offsetHeight }
	resizeFrom = { x: event.clientX, y: event.clientY, edge, box: from }
	resizing.value = true
	window.addEventListener("pointermove", onResize)
	window.addEventListener("pointerup", endResize, { once: true })
}
function onResize(event) {
	const parent = box.value?.offsetParent
	if (!parent) return
	const { x, y, edge, box: from } = resizeFrom
	// Up to the map's edges, so the opposite side never has to move.
	const dx = edge.includes("w")
		? Math.max(MARGIN - from.left, event.clientX - x)
		: Math.min(parent.clientWidth - props.coveredRight - MARGIN - from.left - from.width, event.clientX - x)
	const dy = edge.includes("n")
		? Math.max(MARGIN - from.top, event.clientY - y)
		: Math.min(parent.clientHeight - MARGIN - from.top - from.height, event.clientY - y)
	const next = resizedBox(from, edge, dx, dy, MIN_SIZE)
	place.value = { left: next.left, top: next.top }
	size.value = { width: Math.round(next.width), height: Math.round(next.height) }
}
function endResize() {
	resizing.value = false
	window.removeEventListener("pointermove", onResize)
	localStorage.setItem(SIZE_KEY, JSON.stringify(size.value))
	localStorage.setItem(PLACE_KEY, JSON.stringify(place.value))
	toBottom()
}
onBeforeUnmount(() => {
	window.removeEventListener("pointermove", onDrag)
	window.removeEventListener("pointermove", onResize)
})

// Sending keeps the cursor in the field (#2414), so the conversation can go on.
// Esc closes the chat (PM, 2026-12-19); the keys go back to the map. Docked in a meeting it only
// leaves the field (the meeting has its own Esc).
const emit = defineEmits(["close", "open-thread", "close-thread", "pick"])
function close(event) {
	// What is open on the input closes first: the "@" list, the emoji menu, the quote (#2476).
	if (choices.value.length) return (mention.value = null)
	if (emojiOpen.value) return (emojiOpen.value = false)
	if (quoting.value && !props.thread) return dropQuote()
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
	const inThread = Boolean(props.thread && props.onReply)
	const send = inThread ? props.onReply : props.onSend
	// What else goes with it (#2476): the people tagged, and the message quoted (not in a thread).
	const extra = {}
	const tagged = mentionsIn(text, picked)
	if (tagged.length) extra.mentions = tagged
	const quoted = !inThread ? quoting.value : null
	if (quoted) Object.assign(extra, { reply_to: quoted.name, quote: quoted })
	draft.value = ""
	quoting.value = null
	picked.clear()
	mention.value = null
	emojiOpen.value = false
	focus()
	const sent = await (Object.keys(extra).length ? send(text, extra) : send(text))
	if (!sent && !draft.value) {
		draft.value = text
		if (quoted) quoting.value = quoted
	}
}

// --- Mentions, quotes and emoji (#2476) -----------------------------------------------------------
const quoting = ref(null)
const picked = new Map()
const mention = ref(null)
const choiceIndex = ref(0)
const emojiOpen = ref(false)
const emojiBox = ref(null)
const emojiButton = ref(null)
const emojiGroups = EMOJI_GROUPS
const choices = computed(() =>
	mention.value && props.mentionables.length ? mentionChoices(props.mentionables, mention.value.query, props.me) : []
)

function quote(message) {
	if (message.pending) return
	quoting.value = message
	focus()
}
function dropQuote() {
	quoting.value = null
	focus()
}
function findMention() {
	const el = input.value
	mention.value = el && props.mentionables.length ? mentionAt(draft.value, el.selectionStart ?? draft.value.length) : null
	choiceIndex.value = 0
}
function setCaret(at) {
	nextTick(() => {
		input.value?.focus({ preventScroll: true })
		input.value?.setSelectionRange(at, at)
	})
}
function pick(person) {
	const caret = input.value?.selectionStart ?? draft.value.length
	const next = insertMention(draft.value, mention.value, caret, person)
	draft.value = next.text
	picked.set(person.user, person)
	mention.value = null
	setCaret(next.caret)
}
function addEmoji(emoji) {
	const next = insertAt(draft.value, input.value?.selectionStart, emoji)
	draft.value = next.text
	emojiOpen.value = false
	setCaret(next.caret)
}
function onKey(event) {
	if (!choices.value.length) return
	const keys = { ArrowDown: 1, ArrowUp: -1 }
	if (event.key in keys) {
		event.preventDefault()
		choiceIndex.value = (choiceIndex.value + keys[event.key] + choices.value.length) % choices.value.length
	} else if (event.key === "Enter" || event.key === "Tab") {
		event.preventDefault()
		pick(choices.value[choiceIndex.value])
	}
}
// A click anywhere else closes the emoji menu.
function onOutside(event) {
	if (!emojiOpen.value) return
	if (emojiBox.value?.contains(event.target) || emojiButton.value?.contains(event.target)) return
	emojiOpen.value = false
}
onMounted(() => window.addEventListener("pointerdown", onOutside, true))
onBeforeUnmount(() => window.removeEventListener("pointerdown", onOutside, true))

function toBottom() {
	nextTick(() => list.value && (list.value.scrollTop = list.value.scrollHeight))
}
// New channel messages scroll down, unless a thread is unfolded or one has scrolled up to read: then
// the place stays (my own always show). By the last message, not the count: a full list keeps its length.
const NEAR_BOTTOM = 80
function atBottom() {
	const el = list.value
	return !el || el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_BOTTOM
}
watch(
	() => [props.title, props.messages[props.messages.length - 1]?.name],
	([title], [before] = []) => {
		if (props.thread) return
		const last = props.messages[props.messages.length - 1]
		if (title !== before || last?.owner === props.me || atBottom()) toBottom()
	},
	{ immediate: true }
)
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
	touch-action: none;
}
.channel-chat--dragging .channel-chat__handle {
	cursor: grabbing;
}
.channel-chat--window {
	container-type: size;
}
/* The people need room beside the chat; the map shows them anyway. */
.channel-chat__people {
	display: none;
}
@container (min-width: 440px) {
	.channel-chat__people {
		display: flex;
	}
}
/* The chat's own frame in the window: the same see-through colour, only outlined. */
.channel-chat__panel {
	border-color: hsl(var(--area-h) 55% 55% / 0.45);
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
.channel-chat__menu {
	background: hsl(var(--area-h) 30% 12%);
	border: 1px solid hsl(var(--area-h) 40% 35%);
	box-shadow: 0 6px 18px rgba(0, 0, 0, 0.45);
	z-index: 20;
}
.channel-chat__emoji {
	width: 1.75rem;
	height: 1.75rem;
	border-radius: 0.375rem;
	font-size: 1rem;
	line-height: 1.75rem;
	text-shadow: none;
}
.channel-chat__emoji:hover {
	background: rgba(255, 255, 255, 0.15);
}
.channel-chat__quoting {
	background: rgba(0, 0, 0, 0.25);
	border-left: 2px solid rgba(255, 255, 255, 0.6);
}
.channel-chat__replying {
	color: hsl(var(--thread-h) 80% 80%);
}
</style>
