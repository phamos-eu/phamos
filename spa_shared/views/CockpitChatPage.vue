<template>
	<!-- The cockpit's chat: one Raven channel per cockpit, linked to its department. The chat takes
	     the whole page; "Start chat" / "Join chat" show in its place until the user is in it. -->
	<div class="flex h-full min-h-0 flex-col bg-surface-white dark:bg-surface-gray-1">
		<div v-if="error" class="flex flex-1 items-center justify-center px-6 text-center text-sm text-ink-red-4">
			{{ error }}
		</div>
		<div v-else-if="!record" class="flex flex-1 items-center justify-center text-sm text-ink-gray-5">
			{{ __("Loading the chat…") }}
		</div>
		<template v-else>
			<div
				v-if="chatOff"
				class="flex flex-1 flex-col items-center justify-center gap-2 px-6 text-center text-sm text-ink-gray-5"
			>
				<FeatherIcon name="message-circle" class="h-8 w-8 text-ink-gray-4" />
				{{ __("The chat is off on this site (Raven or Issue Chat in phamos Settings).") }}
			</div>
			<ChatDockHost v-else :record-name="record" class="min-h-0 flex-1" />
			<!-- Owns the chat and lays it into the host above; its own button steps aside there. -->
			<div class="hidden">
				<IssueChatButton doctype="Department" :record-name="record" :subject="label" :api="api" />
			</div>
		</template>
	</div>
</template>

<script setup>
import { computed, ref } from "vue"
import { call, FeatherIcon } from "frappe-ui"
import ChatDockHost from "@spa/panels/ChatDockHost.vue"
import IssueChatButton from "@spa/components/IssueChatButton.vue"
import { issueChatStore } from "@spa/issueChatStore.js"
import { __ } from "@spa/utils/i18n.js"

const props = defineProps({
	/** The cockpit's API module (get_cockpit_chat_record, get_/ensure_department_chat) */
	api: { type: String, required: true },
	/** The cockpit's name, for the chat's title */
	label: { type: String, default: "" },
})

const record = ref("")
const error = ref("")
const chatOff = computed(() => issueChatStore.chats[record.value]?.enabled === false)

call(`${props.api}.get_cockpit_chat_record`)
	.then((name) => (record.value = name))
	.catch((e) => (error.value = e?.messages?.[0] || e?.message || __("The chat could not be loaded.")))
</script>
