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
		<div v-else class="flex min-h-0 w-full max-w-5xl flex-1 gap-3">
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
				:sending="sending"
				:name-of="nameOf"
				:on-send="send"
				:thread="thread"
				:on-reply="reply"
				:focus-token="focusToken"
				@open-thread="openThread"
				@close-thread="thread = null"
			/>
		</div>
		<!-- Who is in the chat: their Ophice chips, me with my ring. -->
		<aside class="flex w-44 flex-shrink-0 flex-col gap-1.5" :aria-label="__('People in this chat')">
			<p class="flex-shrink-0 px-1 pt-1 text-xs font-medium text-ink-gray-6">
				{{ __("In this chat ({0})", [members.length]) }}
			</p>
			<ul class="cockpit-chat__people min-h-0 flex-1 overflow-y-auto rounded-lg border border-outline-gray-2 bg-surface-white px-2 py-3 dark:bg-surface-gray-2" data-testid="cockpit-chat-people">
				<li v-for="p in members" :key="p.user" class="flex flex-col items-center gap-1 pb-5" :title="p.full_name">
					<ChipFigure :user="p.user" :label="p.full_name" :image="p.image" :ring="p.user === me" />
					<span class="mt-4 w-full truncate text-center text-xs text-ink-gray-7">{{ p.full_name }}</span>
				</li>
			</ul>
		</aside>
		</div>
	</div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from "vue"
import { call, FeatherIcon, toast } from "frappe-ui"
import ChannelChat from "@spa/components/ChannelChat.vue"
import ChipFigure from "@spa/components/ChipFigure.vue"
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
const sending = ref(false)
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
		state.value = { ...state.value, messages: next.messages, members: next.members }
		const open = thread.value
		if (open && !open.loading) {
			const data = await call(`${props.api}.get_cockpit_chat_thread`, { message: open.root.name })
			if (thread.value?.root.name === open.root.name) thread.value = { ...data, loading: false }
		}
	} catch {
		// The next round tries again.
	}
}

async function send(text) {
	text = (text || "").trim()
	if (!text || sending.value) return false
	sending.value = true
	try {
		const message = await call(`${props.api}.send_cockpit_chat_message`, { text })
		if (!state.value.messages.some((m) => m.name === message.name)) {
			state.value = { ...state.value, messages: [...state.value.messages, message] }
		}
		return true
	} catch (e) {
		failed(e)
		return false
	} finally {
		sending.value = false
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
	if (!open || !text || sending.value) return false
	sending.value = true
	try {
		const message = await call(`${props.api}.send_cockpit_chat_reply`, { message: open.root.name, text })
		if (thread.value?.root.name === open.root.name && !thread.value.messages.some((m) => m.name === message.name)) {
			thread.value = { ...thread.value, messages: [...thread.value.messages, message] }
		}
		// The count under the message in the channel
		state.value = {
			...state.value,
			messages: state.value.messages.map((m) => (m.name === open.root.name ? { ...m, replies: (m.replies || 0) + 1 } : m)),
		}
		return true
	} catch (e) {
		failed(e)
		return false
	} finally {
		sending.value = false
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
