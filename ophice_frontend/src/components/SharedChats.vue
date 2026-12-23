<template>
	<!-- Every chat I share with the people selected (#2468): "Only us" first, then "Also with
	     others", faded, with +N. A click opens it in the chat box of the selection (#2467). -->
	<div
		class="w-80 rounded-xl border border-outline-gray-2 bg-surface-white p-2 text-sm text-ink-gray-9 shadow-2xl"
		role="dialog"
		:aria-label="__('Shared chats')"
		data-no-pan
		data-testid="shared-chats"
		@keydown.esc.stop.prevent="$emit('close')"
	>
		<div class="flex items-center gap-2 px-1.5 pb-1">
			<span class="min-w-0 flex-1 truncate text-xs font-medium text-ink-gray-5">{{ __("Shared chats") }}</span>
			<button type="button" class="rounded p-0.5 text-ink-gray-5 hover:bg-surface-gray-2" :title="__('Close')" @click="$emit('close')">
				<FeatherIcon name="x" class="h-4 w-4" />
			</button>
		</div>
		<p v-if="loading && !data" class="px-1.5 py-1 text-xs text-ink-gray-5">{{ __("Loading…") }}</p>
		<p v-else-if="error" class="px-1.5 py-1 text-xs text-ink-red-4">{{ error }}</p>
		<template v-else-if="data">
			<div v-if="!data.total_only_us && !data.total_with_others" class="px-1.5 py-1.5" data-testid="shared-chats-empty">
				<p class="pb-2 text-xs text-ink-gray-6">{{ __("No chats together yet.") }}</p>
				<Button size="sm" variant="subtle" @click="$emit('chat')">
					<template #prefix><FeatherIcon name="message-circle" class="h-3.5 w-3.5" /></template>
					{{ __("Chat") }}
				</Button>
			</div>
			<div class="max-h-80 overflow-y-auto">
				<template v-for="section in sections" :key="section.key">
					<template v-if="section.total">
						<p class="px-1.5 pb-0.5 pt-2 text-xs font-medium text-ink-gray-5">{{ section.title }}</p>
						<button
							v-for="row in section.rows"
							:key="row.channel"
							type="button"
							class="flex w-full items-center gap-2 rounded-lg px-1.5 py-1.5 text-left hover:bg-surface-gray-2"
							:class="{ 'opacity-60 hover:opacity-100': section.key === 'with_others' }"
							:data-testid="`shared-chat-${section.key}`"
							@click="$emit('open', row.channel)"
						>
							<FeatherIcon :name="icon(row)" class="h-4 w-4 flex-shrink-0 text-ink-gray-6" />
							<span class="min-w-0 flex-1 truncate" :class="{ 'font-semibold': row.unread }">{{ row.label }}</span>
							<!-- +N: the others in it besides us (their names on hover). -->
							<span
								v-if="row.others.count"
								class="flex flex-shrink-0 items-center gap-1 text-xs text-ink-gray-5"
								:title="row.others.people.map((p) => p.full_name).join(', ')"
								data-testid="shared-chat-others"
							>
								<span class="flex -space-x-1">
									<span v-for="p in row.others.people.slice(0, 3)" :key="p.user" class="rounded-full ring-1 ring-surface-white">
										<UserAvatar :name="p.user" :label="p.full_name" :image="p.user_image" size="xs" />
									</span>
								</span>
								+{{ row.others.count }}
							</span>
							<span
								v-if="row.unread"
								class="flex-shrink-0 rounded-full bg-surface-red-5 px-1.5 text-[10px] font-semibold leading-4 text-ink-white"
								:title="__('{0} unread', [row.unread])"
								data-testid="shared-chat-unread"
							>
								{{ row.unread > 99 ? "99+" : row.unread }}
							</span>
							<span v-else-if="row.last_message_at" class="flex-shrink-0 text-xs text-ink-gray-5">{{ ago(row.last_message_at) }}</span>
						</button>
						<button
							v-if="section.total > section.rows.length"
							type="button"
							class="w-full rounded-lg px-1.5 py-1 text-left text-xs text-ink-gray-6 hover:bg-surface-gray-2"
							:data-testid="`shared-chats-all-${section.key}`"
							@click="showAll"
						>
							{{ __("Show all ({0})", [section.total]) }}
						</button>
					</template>
				</template>
			</div>
		</template>
	</div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue"
import { Button, call, FeatherIcon } from "frappe-ui"
import UserAvatar from "@spa/components/UserAvatar.vue"
import { __ } from "@spa/utils/i18n.js"
import { relativeTime } from "../utils/ophiceTime.js"
import { sharedSections } from "../utils/sharedChats.js"

const props = defineProps({
	/** The people selected who can chat (no guests). */
	users: { type: Array, required: true },
})
defineEmits(["open", "close", "chat"])

const data = ref(null)
const loading = ref(false)
const error = ref("")
const all = ref(false)
// Only the newest answer counts (the selection can change while one loads).
let asked = 0

const sections = computed(() => sharedSections(data.value, { onlyUs: __("Only us"), withOthers: __("Also with others") }))

function icon(row) {
	if (row.type === "DM") return "user"
	return row.type === "Private" ? "lock" : "hash"
}

function ago(value) {
	const date = new Date(String(value))
	return Number.isNaN(date.getTime()) ? "" : relativeTime(date)
}

function errorText(e) {
	const first = Array.isArray(e?.messages) ? e.messages[0] : e?.message
	return typeof first === "string" ? new DOMParser().parseFromString(first, "text/html").body.textContent : ""
}

async function load() {
	const ticket = ++asked
	if (!props.users.length) {
		data.value = null
		return
	}
	loading.value = true
	try {
		const answer = await call("phamos.api.ophice_chat.get_shared_chats", { users: props.users, show_all: all.value ? 1 : 0 })
		if (ticket !== asked) return
		data.value = answer
		error.value = ""
	} catch (e) {
		if (ticket === asked) error.value = errorText(e) || __("The chats could not be loaded.")
	} finally {
		if (ticket === asked) loading.value = false
	}
}

function showAll() {
	all.value = true
	load()
}

// Another selection: from the top again, ten per section.
watch(
	() => props.users.join("|"),
	() => {
		all.value = false
		load()
	},
	{ immediate: true }
)
// Unread numbers move while it is open (messages come in, a chat is read): now and then again.
const timer = setInterval(load, 30000)
onBeforeUnmount(() => clearInterval(timer))
defineExpose({ reload: load })
</script>
