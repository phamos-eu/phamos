<template>
	<!-- Every chat I share with the people selected (#2468): "Only us" first, then "Also with
	     others", faded, with +N. Inside the dialogs of one or several people; a click opens the chat
	     in its box (#2467). The newest always show; the rest unfolds with "Older chats" (PM, 2026-12-23). -->
	<div class="text-sm text-ink-gray-9" role="group" :aria-label="__('Shared chats')" data-no-pan data-testid="shared-chats">
		<p v-if="loading && !data" class="px-1.5 py-1 text-xs text-ink-gray-5">{{ __("Loading…") }}</p>
		<p v-else-if="error" class="px-1.5 py-1 text-xs text-ink-red-4">{{ error }}</p>
		<template v-else-if="data">
			<!-- The chats below are without them: say so, or "Only us" would look like everyone selected. -->
			<p v-if="leftOut.length" class="px-1.5 py-1 text-xs text-ink-gray-5" data-testid="shared-chats-skipped">
				{{ __("{0} can't chat: no Raven access.", [leftOut.join(", ")]) }}
			</p>
			<p v-if="!data.total_only_us && !data.total_with_others" class="px-1.5 py-1.5 text-xs text-ink-gray-6" data-testid="shared-chats-empty">
				{{ __("No chats together yet.") }}
			</p>
			<div class="shared-chats__list overflow-y-auto" :class="{ 'shared-chats__list--all': unfolded }">
				<template v-for="section in shown.sections" :key="section.key">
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
					</template>
				</template>
			</div>
			<button
				v-if="shown.older || unfolded"
				type="button"
				class="mt-0.5 flex w-full items-center gap-2 rounded-lg px-1.5 py-1.5 text-left text-xs text-ink-gray-6 hover:bg-surface-gray-2"
				:aria-expanded="unfolded"
				:disabled="unfolding"
				data-testid="shared-chats-older"
				@click="toggleOlder"
			>
				<FeatherIcon :name="unfolded ? 'chevron-up' : 'chevron-down'" class="h-3.5 w-3.5" />
				{{ unfolded ? __("Show less") : __("Older chats ({0})", [shown.older]) }}
			</button>
		</template>
	</div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue"
import { call, FeatherIcon } from "frappe-ui"
import UserAvatar from "@spa/components/UserAvatar.vue"
import { __ } from "@spa/utils/i18n.js"
import { relativeTime } from "../utils/ophiceTime.js"
import { newestOnly, sharedSections } from "../utils/sharedChats.js"

const props = defineProps({
	/** The people selected who can chat (no guests). */
	users: { type: Array, required: true },
	/** Names of the guests selected with them: guests have no Raven, so they are left out too. */
	guests: { type: Array, default: () => [] },
})
defineEmits(["open"])

const data = ref(null)
const loading = ref(false)
const error = ref("")
// The older chats: asked for, and there (the list unfolds in one go, not twice).
const all = ref(false)
const unfolding = ref(false)
const unfolded = computed(() => all.value && !unfolding.value)
// Only the newest answer counts (the selection can change while one loads).
let asked = 0

const sections = computed(() => sharedSections(data.value, { onlyUs: __("Only us"), withOthers: __("Also with others") }))
const leftOut = computed(() => [...(data.value?.skipped || []), ...props.guests])
const shown = computed(() => (unfolded.value ? { sections: sections.value, older: 0 } : newestOnly(sections.value)))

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

async function toggleOlder() {
	if (all.value) {
		all.value = false
		return
	}
	all.value = true
	unfolding.value = true
	await load()
	unfolding.value = false
}

// Another selection: only the newest again.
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

<style scoped>
/* Then it scrolls; the older chats get half the window. */
.shared-chats__list {
	max-height: min(20rem, 45vh);
}
.shared-chats__list--all {
	max-height: min(36rem, 50vh);
}
</style>
