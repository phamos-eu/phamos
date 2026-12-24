<template>
	<!-- The cockpit's chat: one Raven channel per cockpit, shown as Ophice shows a channel (bubbles,
	     mine on the right; a click on a message unfolds its thread; one input). Opening the page
	     starts the chat or joins it. On the right the people in it; a click opens my chats with them. -->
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
					:messages="chat.messages.value"
					:title="state.title"
					:me="me"
					:name-of="chat.nameOf"
					:on-send="chat.send"
					:thread="chat.thread.value"
					:on-reply="chat.reply"
					:on-react="chat.react"
					can-quote
					emoji-menu
					:mentionables="members"
					:focus-token="focusToken"
					@open-thread="chat.openThread"
					@close-thread="chat.closeThread"
				/>
			</div>
			<!-- Who is in the chat: their chips as in the Ophice people sidebar, with their status. A click
			     opens my chats with them. -->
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
							:class="{ 'bg-surface-gray-3 ring-1 ring-inset ring-outline-gray-3': person?.user === p.user }"
							:disabled="p.user === me"
							:title="p.user === me ? '' : __('Chat with {0}', [p.full_name])"
							data-testid="cockpit-chat-person"
							@click="openPerson(p)"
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
		<PersonChatsDialog
			v-if="person"
			:key="person.user"
			:cockpit="cockpit"
			:person="person"
			:me="me"
			@close="closePerson"
			@changed="chat.refresh"
		/>
	</div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from "vue"
import { call, FeatherIcon } from "frappe-ui"
import ChannelChat from "@spa/components/ChannelChat.vue"
import PersonChip from "@spa/components/PersonChip.vue"
import PersonChatsDialog from "@spa/components/PersonChatsDialog.vue"
import { useConversation } from "@spa/composables/useConversation.js"
import { statusLine } from "@spa/utils/channelChat.js"
import { sessionUser } from "@spa/session.js"
import { __ } from "@spa/utils/i18n.js"

const props = defineProps({
	/** The cockpit's key in phamos.cockpits.cockpit_chat.CHAT_COCKPITS, e.g. "sales" */
	cockpit: { type: String, required: true },
})

// One set of endpoints for every cockpit's chat; each call names the cockpit.
const API = "phamos.api.cockpit_chat"
const me = sessionUser()
const state = ref(null)
const error = ref("")
const focusToken = ref(0)
const members = computed(() => state.value?.members || [])

const chat = useConversation(
	{
		load: async () => {
			const data = await call(`${API}.get_cockpit_chat_messages`, { cockpit: props.cockpit })
			state.value = { ...state.value, members: data.members }
			return data
		},
		// A quoted reply and the people tagged go along (#2476).
		send: (text, extra) =>
			call(`${API}.send_cockpit_chat_message`, {
				cockpit: props.cockpit,
				text,
				reply_to: extra?.reply_to || null,
				mentions: extra?.mentions?.length ? JSON.stringify(extra.mentions) : null,
			}),
		loadThread: (message) => call(`${API}.get_cockpit_chat_thread`, { cockpit: props.cockpit, message }),
		reply: (message, text, extra) =>
			call(`${API}.send_cockpit_chat_reply`, {
				cockpit: props.cockpit,
				message,
				text,
				mentions: extra?.mentions?.length ? JSON.stringify(extra.mentions) : null,
			}),
		react: (message, emoji) => call(`${API}.react_cockpit_chat_message`, { cockpit: props.cockpit, message, emoji }),
	},
	me
)

/** The person whose chats are open in the dialog, or null */
const person = ref(null)
// A click on the open person's own chip first closes the dialog (a click outside it): it stays closed.
let closed = { user: null, at: 0 }
function openPerson(p) {
	if (p.user === me || (closed.user === p.user && Date.now() - closed.at < 400)) return
	person.value = p
}
function closePerson() {
	closed = { user: person.value?.user, at: Date.now() }
	person.value = null
	focusToken.value++
}

async function open() {
	error.value = ""
	person.value = null
	try {
		state.value = await call(`${API}.open_cockpit_chat`, { cockpit: props.cockpit })
		if (state.value.enabled) {
			chat.show(state.value)
			chat.startPolling()
		}
		focusToken.value++
	} catch (e) {
		error.value = e?.messages?.[0] || e?.message || __("The chat could not be loaded.")
	}
}
onMounted(open)
// The Implementation Cockpit keeps this page when another Implementation is picked (#2475).
watch(() => props.cockpit, open)
</script>
