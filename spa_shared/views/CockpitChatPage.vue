<template>
	<!-- The cockpit's chat: one Raven channel per cockpit, shown as Ophice shows a channel (bubbles,
	     mine on the right; a click on a message unfolds its thread; one input). Opening the page
	     starts the chat or joins it. -->
	<div class="flex h-full min-h-0 flex-col items-center bg-surface-gray-1 px-3 py-3">
		<div v-if="error" class="flex flex-1 items-center justify-center px-6 text-center text-sm text-ink-red-4">
			{{ error }}
		</div>
		<div v-else-if="!state" class="flex flex-1 items-center justify-center text-sm text-ink-gray-5">
			{{ __("Loading the chat…") }}
		</div>
		<div
			v-else-if="!state.enabled"
			class="flex flex-1 flex-col items-center justify-center gap-2 px-6 text-center text-sm text-ink-gray-5"
		>
			<FeatherIcon name="message-circle" class="h-8 w-8 text-ink-gray-4" />
			{{ __("The chat is off on this site (Raven or Issue Chat in phamos Settings).") }}
		</div>
		<div v-else class="flex min-h-0 w-full max-w-6xl flex-1 gap-3">
		<div class="flex min-h-0 min-w-0 flex-1 flex-col gap-1.5">
			<div class="flex flex-shrink-0 justify-end">
				<a
					:href="state.url"
					target="_blank"
					rel="noopener"
					class="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs text-ink-gray-6 hover:bg-surface-gray-2 hover:text-ink-gray-9"
					:title="__('Open this chat in Raven, in a new window')"
				>
					<FeatherIcon name="external-link" class="h-3.5 w-3.5" />
					{{ __("Open in Raven") }}
				</a>
			</div>
			<ChannelChat
				class="min-h-0 flex-1"
				docked
				solid
				:messages="state.messages"
				:title="state.title"
				:me="me"
				:name-of="nameOf"
				:on-send="send"
				:thread="thread"
				:on-reply="reply"
				:focus-token="focusToken"
				@open-thread="openThread"
				@close-thread="thread = null"
			/>
		</div>
		<!-- My existing direct message with the person picked on the right (read only; Raven to write). -->
		<section
			v-if="dm"
			class="cockpit-chat__dm flex w-80 flex-shrink-0 flex-col rounded-lg text-xs text-white"
			:aria-label="__('Direct messages with {0}', [dm.full_name])"
			data-testid="cockpit-chat-dm"
		>
			<header class="flex flex-shrink-0 items-center gap-1.5 border-b border-white/15 px-2.5 py-1 font-semibold">
				<FeatherIcon name="user" class="h-3 w-3 flex-shrink-0" />
				<span class="min-w-0 flex-1 truncate">{{ __("Direct messages with {0}", [dm.full_name]) }}</span>
				<a
					v-if="dm.url"
					:href="dm.url"
					target="_blank"
					rel="noopener"
					class="rounded p-0.5 hover:bg-white/15"
					:title="__('Open in Raven, to write')"
				>
					<FeatherIcon name="external-link" class="h-3 w-3" />
				</a>
				<button type="button" class="rounded p-0.5 hover:bg-white/15" :title="__('Close')" @click="dm = null">
					<FeatherIcon name="x" class="h-3 w-3" />
				</button>
			</header>
			<div ref="dmList" class="min-h-0 flex-1 space-y-1 overflow-y-auto px-2 py-1.5">
				<p v-if="dm.loading" class="opacity-70">{{ __("Loading…") }}</p>
				<p v-else-if="!dm.channel" class="opacity-70">{{ __("No direct messages with {0} yet.", [dm.full_name]) }}</p>
				<ChannelChatMessage v-for="m in dm.messages" v-else :key="m.name" :message="m" :me="me" :name-of="nameOf" />
			</div>
		</section>
		<!-- Who is in the chat: their chips as in the Ophice people sidebar, with their status. A click
		     shows my direct messages with them. -->
		<aside class="flex w-56 flex-shrink-0 flex-col gap-1.5" :aria-label="__('People in this chat')">
			<p class="flex-shrink-0 px-1 pt-1 text-xs font-medium text-ink-gray-6">
				{{ __("In this chat ({0})", [members.length]) }}
			</p>
			<ul
				class="min-h-0 flex-1 overflow-y-auto rounded-lg border border-outline-gray-2 bg-surface-white px-1.5 py-1.5 dark:bg-surface-gray-2"
				data-testid="cockpit-chat-people"
			>
				<li v-for="p in members" :key="p.user">
					<button
						type="button"
						class="flex w-full items-center gap-2.5 rounded-lg px-1.5 py-1.5 text-left hover:bg-surface-gray-2 disabled:cursor-default disabled:hover:bg-transparent"
						:class="{ 'bg-surface-gray-3 ring-1 ring-inset ring-outline-gray-3': dm?.user === p.user }"
						:disabled="p.user === me"
						:title="p.user === me ? '' : __('Show your direct messages with {0}', [p.full_name])"
						data-testid="cockpit-chat-person"
						@click="showDm(p)"
					>
						<PersonChip :person="p" :me="me" />
						<span class="min-w-0 flex-1">
							<span class="block truncate text-sm text-ink-gray-9">
								{{ p.full_name }}<span v-if="p.user === me" class="text-ink-gray-5"> ({{ __("you") }})</span>
							</span>
							<span class="block truncate text-xs text-ink-gray-5">{{ statusLine(p) }}</span>
						</span>
						<FeatherIcon
							v-if="p.has_dm && p.user !== me"
							name="message-square"
							class="h-3.5 w-3.5 flex-shrink-0 text-ink-gray-5"
							:aria-label="__('You have direct messages')"
						/>
					</button>
				</li>
			</ul>
		</aside>
		</div>
	</div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue"
import { call, FeatherIcon, toast } from "frappe-ui"
import ChannelChat from "@spa/components/ChannelChat.vue"
import ChannelChatMessage from "@spa/components/ChannelChatMessage.vue"
import PersonChip from "@spa/components/PersonChip.vue"
import { statusLine } from "@spa/utils/channelChat.js"
import { useDocRealtime } from "@spa/composables/useDocRealtime.js"
import { sessionUser } from "@spa/session.js"
import { __ } from "@spa/utils/i18n.js"

const props = defineProps({
	/** The cockpit's API module (open_cockpit_chat, get_cockpit_chat_messages, …) */
	api: { type: String, required: true },
})

// Realtime may be down (it is on the local bench): poll as well, so the chat still catches up.
const POLL_MS = 10000

const me = sessionUser()
const state = ref(null)
const error = ref("")
/** The unfolded thread: { root, messages, loading } or null */
const thread = ref(null)
const focusToken = ref(0)

const names = computed(() => {
	const map = {}
	for (const m of [...(state.value?.messages || []), ...(thread.value?.messages || [])]) {
		if (m.full_name) map[m.owner] = m.full_name
	}
	return map
})
const nameOf = (user) => names.value[user] || user
const members = computed(() => state.value?.members || [])

/** My direct messages with someone in the chat: { user, full_name, channel, url, messages, loading } or null */
const dm = ref(null)
const dmList = ref(null)
async function showDm(person) {
	if (person.user === me) return
	if (dm.value?.user === person.user) return (dm.value = null)
	dm.value = { user: person.user, full_name: person.full_name, channel: null, messages: [], loading: true }
	try {
		const data = await call(`${props.api}.get_cockpit_chat_direct_messages`, { user: person.user })
		if (dm.value?.user !== person.user) return
		dm.value = { ...data, loading: false }
		nextTick(() => dmList.value && (dmList.value.scrollTop = dmList.value.scrollHeight))
	} catch (e) {
		if (dm.value?.user === person.user) dm.value = null
		failed(e)
	}
}

function failed(e) {
	toast({ title: e?.messages?.[0] || e?.message || String(e), icon: "alert-circle" })
}

async function open() {
	try {
		state.value = await call(`${props.api}.open_cockpit_chat`)
		focusToken.value++
	} catch (e) {
		error.value = e?.messages?.[0] || e?.message || __("The chat could not be loaded.")
	}
}

async function refresh() {
	if (!state.value?.enabled) return
	try {
		const next = await call(`${props.api}.get_cockpit_chat_messages`)
		const pending = state.value.messages.filter((m) => m.pending)
		state.value = { ...state.value, messages: [...next.messages, ...pending], members: next.members }
		const open = thread.value
		if (open && !open.loading) {
			const data = await call(`${props.api}.get_cockpit_chat_thread`, { message: open.root.name })
			if (thread.value?.root.name === open.root.name) {
				const pendingReplies = thread.value.messages.filter((m) => m.pending)
				thread.value = { ...data, messages: [...data.messages, ...pendingReplies], loading: false }
			}
		}
	} catch {
		// The next round tries again.
	}
}

// Sending shows the message at once (speed, PM 2026-12-22): a pending bubble, swapped for the
// server's row when it answers, taken out again if it fails.
let pendingId = 0
function pendingMessage(text) {
	const now = new Date()
	const pad = (n) => String(n).padStart(2, "0")
	const creation = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`
	return { name: `pending-${++pendingId}`, owner: me, full_name: nameOf(me), text, creation, replies: 0, pending: true }
}
function swap(list, from, to) {
	const without = list.filter((m) => m.name !== from && m.name !== to?.name)
	return to ? [...without, to] : without
}

async function send(text) {
	text = (text || "").trim()
	if (!text) return false
	const pending = pendingMessage(text)
	state.value = { ...state.value, messages: [...state.value.messages, pending] }
	try {
		const message = await call(`${props.api}.send_cockpit_chat_message`, { text })
		state.value = { ...state.value, messages: swap(state.value.messages, pending.name, message) }
		return true
	} catch (e) {
		state.value = { ...state.value, messages: swap(state.value.messages, pending.name, null) }
		failed(e)
		return false
	}
}

async function openThread(message) {
	thread.value = { root: message, messages: [], loading: true }
	try {
		const data = await call(`${props.api}.get_cockpit_chat_thread`, { message: message.name })
		if (thread.value?.root.name === message.name) thread.value = { ...data, loading: false }
	} catch (e) {
		if (thread.value?.root.name === message.name) thread.value = null
		failed(e)
	}
}

async function reply(text) {
	const open = thread.value
	text = (text || "").trim()
	if (!open || !text) return false
	const root = open.root.name
	const pending = pendingMessage(text)
	const inThread = (fn) => {
		if (thread.value?.root.name === root) thread.value = { ...thread.value, messages: fn(thread.value.messages) }
	}
	inThread((list) => [...list, pending])
	// The count under the message in the channel
	state.value = {
		...state.value,
		messages: state.value.messages.map((m) => (m.name === root ? { ...m, replies: (m.replies || 0) + 1 } : m)),
	}
	try {
		const message = await call(`${props.api}.send_cockpit_chat_reply`, { message: root, text })
		inThread((list) => swap(list, pending.name, message))
		return true
	} catch (e) {
		inThread((list) => swap(list, pending.name, null))
		state.value = {
			...state.value,
			messages: state.value.messages.map((m) => (m.name === root ? { ...m, replies: Math.max(0, (m.replies || 1) - 1) } : m)),
		}
		failed(e)
		return false
	}
}

// Raven announces new messages in the channel's room, and replies in the thread's own room.
let refreshTimer = null
function soon() {
	clearTimeout(refreshTimer)
	refreshTimer = setTimeout(refresh, 300)
}
useDocRealtime({ doctype: "Raven Channel", name: computed(() => state.value?.channel || null) }).on("message_created", soon)
useDocRealtime({ doctype: "Raven Channel", name: computed(() => thread.value?.root.name || null) }).on("message_created", soon)

let timer = null
onMounted(() => {
	open()
	timer = setInterval(refresh, POLL_MS)
})
onBeforeUnmount(() => {
	clearInterval(timer)
	clearTimeout(refreshTimer)
})
</script>

<style scoped>
/* As the cockpit chat beside it (ChannelChat, solid). */
.cockpit-chat__dm {
	background: hsl(210 30% 14%);
	border: 1px solid hsl(210 40% 30%);
	text-shadow: 0 1px 1px rgba(0, 0, 0, 0.6);
}
</style>
