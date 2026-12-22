<template>
	<!--
		Chats with one person (a click on their chip in the cockpit chat), as Ophice's "Chat with"
		menu lists them: our direct message first, then the channels we share. Unlike there, the chat
		opens right here, written and read as the cockpit chat is (bubbles, threads unfold, one input).
		X, Esc or a click outside closes it. Dragged by its top bar, resized at its edges and corners,
		kept inside the window; where it was is kept for the next time.
	-->
	<div
		ref="root"
		class="person-chats fixed z-50 flex overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-white text-sm text-ink-gray-9 shadow-2xl"
		:style="position"
		role="dialog"
		:aria-label="__('Chats with {0}', [person.full_name])"
		data-testid="person-chats"
		tabindex="-1"
	>
		<div
			v-for="edge in EDGES"
			:key="edge"
			:class="['person-chats__resize', `person-chats__resize--${edge}`]"
			:data-testid="`person-chats-resize-${edge}`"
			@pointerdown.prevent="startResize($event, edge)"
		/>
		<!-- Which chat -->
		<nav class="flex w-48 flex-shrink-0 flex-col border-r border-outline-gray-2 p-2" :aria-label="__('Chats')">
			<div class="flex cursor-move select-none items-center gap-2 px-1.5 pb-2" data-testid="person-chats-drag" @pointerdown="startMove">
				<PersonChip :person="person" :me="me" />
				<span class="min-w-0 flex-1 truncate font-medium">{{ person.full_name }}</span>
			</div>
			<p v-if="loading" class="px-1.5 py-1 text-xs text-ink-gray-5">{{ __("Loading…") }}</p>
			<template v-else>
				<button
					type="button"
					class="flex w-full items-center gap-2 rounded-lg px-1.5 py-1.5 text-left hover:bg-surface-gray-2"
					:class="{ 'bg-surface-gray-3': picked === DM }"
					data-testid="person-chats-dm"
					@click="pick(DM)"
				>
					<FeatherIcon name="message-circle" class="h-4 w-4 flex-shrink-0 text-ink-gray-6" />
					<span class="min-w-0 flex-1 truncate">{{ options?.dm ? __("Direct message") : __("New direct message") }}</span>
				</button>
				<template v-if="options?.chats?.length">
					<p class="px-1.5 pb-0.5 pt-2 text-xs font-medium text-ink-gray-5">{{ __("Chats together") }}</p>
					<div class="min-h-0 flex-1 overflow-y-auto">
						<button
							v-for="chat in options.chats"
							:key="chat.channel"
							type="button"
							class="flex w-full items-center gap-2 rounded-lg px-1.5 py-1.5 text-left hover:bg-surface-gray-2"
							:class="{ 'bg-surface-gray-3': picked === chat.channel }"
							:title="chat.label"
							data-testid="person-chats-channel"
							@click="pick(chat.channel)"
						>
							<FeatherIcon :name="chat.type === 'Private' ? 'lock' : 'hash'" class="h-4 w-4 flex-shrink-0 text-ink-gray-6" />
							<span class="min-w-0 flex-1 truncate">{{ chat.label }}</span>
						</button>
					</div>
				</template>
			</template>
		</nav>
		<!-- The chat picked -->
		<div class="flex min-w-0 flex-1 flex-col gap-1.5 p-2">
			<div class="flex flex-shrink-0 cursor-move select-none items-center gap-1" @pointerdown="startMove">
				<FeatherIcon name="move" class="ml-1 h-3 w-3 text-ink-gray-4" :title="__('Drag to move')" />
				<span class="flex-1" />
				<a
					v-if="url"
					:href="url"
					target="_blank"
					rel="noopener"
					class="rounded p-1 text-ink-gray-5 hover:bg-surface-gray-2 hover:text-ink-gray-9"
					:title="__('Open in Raven')"
				>
					<FeatherIcon name="external-link" class="h-3.5 w-3.5" />
				</a>
				<button
					type="button"
					class="rounded p-1 text-ink-gray-5 hover:bg-surface-gray-2 hover:text-ink-gray-9"
					:title="__('Close (Esc)')"
					data-testid="person-chats-close"
					@click="$emit('close')"
				>
					<FeatherIcon name="x" class="h-4 w-4" />
				</button>
			</div>
			<ChannelChat
				class="min-h-0 flex-1"
				docked
				solid
				:messages="chat.messages.value"
				:title="title"
				:me="me"
				:name-of="chat.nameOf"
				:on-send="chat.send"
				:thread="chat.thread.value"
				:on-reply="chat.reply"
				:focus-token="focusToken"
				:placeholder="picked === DM ? __('Write to {0}… (Enter)', [person.full_name]) : __('Write in this chat… (Enter)')"
				@open-thread="chat.openThread"
				@close-thread="chat.closeThread"
			/>
		</div>
	</div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from "vue"
import { call, FeatherIcon } from "frappe-ui"
import ChannelChat from "@spa/components/ChannelChat.vue"
import PersonChip from "@spa/components/PersonChip.vue"
import { useConversation } from "@spa/composables/useConversation.js"
import { __ } from "@spa/utils/i18n.js"

const props = defineProps({
	/** The cockpit's key (phamos.api.cockpit_chat names it in every call) */
	cockpit: { type: String, required: true },
	/** { user, full_name, image, online, status } */
	person: { type: Object, required: true },
	me: { type: String, required: true },
})
const emit = defineEmits(["close", "changed"])

const DM = "__dm__"
const root = ref(null)
const options = ref(null)
const loading = ref(true)
/** DM or a channel name */
const picked = ref(null)
const url = ref("")
const focusToken = ref(0)

// First: over the chat, left of the people list, clear of the cockpit's sidebar where the window
// allows. Then where the user put it (kept in this browser), always inside the window.
const RIGHT = 15 * 16 + 24 // the people list and the page's padding
const LEFT = 16 * 16 // the cockpit's sidebar
const MIN_W = 420
const MIN_H = 300
const STORE = "phamos.cockpitChat.chatsWindow"
const EDGES = ["n", "s", "e", "w", "ne", "nw", "se", "sw"]

function firstBox() {
	const room = window.innerWidth - RIGHT - LEFT
	const width = room >= 480 ? Math.min(760, room) : Math.min(760, window.innerWidth - 32)
	const height = Math.min(560, window.innerHeight - 96)
	const left = room >= 480 ? window.innerWidth - RIGHT - width : (window.innerWidth - width) / 2
	return { left, top: Math.max(16, Math.min(80, window.innerHeight - height - 16)), width, height }
}
function inside(b) {
	const width = Math.max(Math.min(MIN_W, window.innerWidth - 16), Math.min(b.width, window.innerWidth - 16))
	const height = Math.max(Math.min(MIN_H, window.innerHeight - 16), Math.min(b.height, window.innerHeight - 16))
	return {
		width,
		height,
		left: Math.max(8, Math.min(b.left, window.innerWidth - width - 8)),
		top: Math.max(8, Math.min(b.top, window.innerHeight - height - 8)),
	}
}
function storedBox() {
	try {
		const b = JSON.parse(localStorage.getItem(STORE) || "null")
		return b && ["left", "top", "width", "height"].every((k) => Number.isFinite(b[k])) ? b : null
	} catch {
		return null
	}
}
const box = ref(inside(storedBox() || firstBox()))
const position = computed(() => ({
	left: `${box.value.left}px`,
	top: `${box.value.top}px`,
	width: `${box.value.width}px`,
	height: `${box.value.height}px`,
}))

// One pointer gesture: move or resize, following the pointer until it lets go.
function follow(event, apply) {
	const start = { x: event.clientX, y: event.clientY, box: { ...box.value } }
	const target = event.currentTarget
	try {
		target.setPointerCapture(event.pointerId)
	} catch {
		// No capture (a pointer the browser does not track): the gesture still follows over the handle.
	}
	// No text gets selected on the page while the pointer moves.
	const userSelect = document.body.style.userSelect
	document.body.style.userSelect = "none"
	const onMove = (e) => (box.value = inside(apply(start.box, e.clientX - start.x, e.clientY - start.y)))
	const onUp = () => {
		target.removeEventListener("pointermove", onMove)
		target.removeEventListener("pointerup", onUp)
		target.removeEventListener("pointercancel", onUp)
		document.body.style.userSelect = userSelect
		localStorage.setItem(STORE, JSON.stringify(box.value))
	}
	target.addEventListener("pointermove", onMove)
	target.addEventListener("pointerup", onUp)
	target.addEventListener("pointercancel", onUp)
}
function startMove(event) {
	if (event.button !== 0 || event.target.closest("button, a, input, textarea")) return
	event.preventDefault()
	follow(event, (b, dx, dy) => ({ ...b, left: b.left + dx, top: b.top + dy }))
}
function startResize(event, edge) {
	if (event.button !== 0) return
	follow(event, (b, dx, dy) => {
		let { left, top, width, height } = b
		if (edge.includes("e")) width = Math.max(MIN_W, b.width + dx)
		if (edge.includes("s")) height = Math.max(MIN_H, b.height + dy)
		if (edge.includes("w")) {
			width = Math.max(MIN_W, b.width - dx)
			left = b.left + b.width - width
		}
		if (edge.includes("n")) {
			height = Math.max(MIN_H, b.height - dy)
			top = b.top + b.height - height
		}
		return { left, top, width, height }
	})
}
function onResizeWindow() {
	box.value = inside(box.value)
}

const pickedChannel = computed(() => (picked.value === DM ? options.value?.dm?.channel || null : picked.value))
const title = computed(() => {
	if (picked.value === DM) return __("Direct message with {0}", [props.person.full_name])
	return options.value?.chats?.find((c) => c.channel === picked.value)?.label || ""
})

const API = (method) => `phamos.api.cockpit_chat.${method}`
const chat = useConversation(
	{
		load: async () => {
			if (!pickedChannel.value) return { channel: null, messages: [] }
			const data = await call(API("get_cockpit_chat_conversation"), { cockpit: props.cockpit, channel: pickedChannel.value })
			url.value = data.url
			return data
		},
		send: async (text) => {
			const answer = await call(API("send_cockpit_chat_conversation_message"), {
				cockpit: props.cockpit,
				text,
				channel: pickedChannel.value,
				user: pickedChannel.value ? undefined : props.person.user,
			})
			if (picked.value === DM && !options.value?.dm) {
				// The first message started our direct message.
				options.value = { ...options.value, dm: { channel: answer.channel } }
				emit("changed")
			}
			return answer
		},
		loadThread: (message) => call(API("get_cockpit_chat_conversation_thread"), { cockpit: props.cockpit, message }),
		reply: (message, text) => call(API("send_cockpit_chat_conversation_reply"), { cockpit: props.cockpit, message, text }),
	},
	props.me
)

async function pick(which) {
	picked.value = which
	url.value = ""
	try {
		await chat.reload()
	} catch (e) {
		chat.failed(e)
	}
	focusToken.value++
}

function onPointerDown(event) {
	if (root.value && !root.value.contains(event.target)) emit("close")
}
// Esc closes. In the input the first Esc folds an open thread or leaves the field (ChannelChat
// keeps that one to itself), the next one closes.
function onKeyDown(event) {
	if (event.key !== "Escape") return
	event.preventDefault()
	emit("close")
}

onMounted(async () => {
	root.value?.focus()
	// After this click: the click that opened it must not close it again.
	setTimeout(() => window.addEventListener("pointerdown", onPointerDown, true))
	window.addEventListener("keydown", onKeyDown)
	window.addEventListener("resize", onResizeWindow)
	chat.startPolling()
	try {
		options.value = await call(API("get_cockpit_chat_person"), { cockpit: props.cockpit, user: props.person.user })
	} catch (e) {
		chat.failed(e)
		emit("close")
		return
	} finally {
		loading.value = false
	}
	pick(DM)
})
onBeforeUnmount(() => {
	window.removeEventListener("pointerdown", onPointerDown, true)
	window.removeEventListener("keydown", onKeyDown)
	window.removeEventListener("resize", onResizeWindow)
})
</script>

<style scoped>
.person-chats__resize {
	position: absolute;
	z-index: 10;
}
.person-chats__resize--n,
.person-chats__resize--s {
	left: 8px;
	right: 8px;
	height: 6px;
	cursor: ns-resize;
}
.person-chats__resize--e,
.person-chats__resize--w {
	top: 8px;
	bottom: 8px;
	width: 6px;
	cursor: ew-resize;
}
.person-chats__resize--n { top: 0; }
.person-chats__resize--s { bottom: 0; }
.person-chats__resize--e { right: 0; }
.person-chats__resize--w { left: 0; }
.person-chats__resize--ne,
.person-chats__resize--nw,
.person-chats__resize--se,
.person-chats__resize--sw {
	width: 12px;
	height: 12px;
}
.person-chats__resize--ne { top: 0; right: 0; cursor: nesw-resize; }
.person-chats__resize--sw { bottom: 0; left: 0; cursor: nesw-resize; }
.person-chats__resize--nw { top: 0; left: 0; cursor: nwse-resize; }
.person-chats__resize--se { bottom: 0; right: 0; cursor: nwse-resize; }
</style>
