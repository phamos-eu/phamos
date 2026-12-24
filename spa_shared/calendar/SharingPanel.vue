<template>
	<!--
		Who sees my calendar and whose calendars I see (#2480), beside the week. Everything is on
		screen and one click does it; long lists scroll inside. It shows what it is given and asks
		with events, the page around it fetches.
	-->
	<aside
		ref="root"
		tabindex="-1"
		class="flex min-h-0 flex-col overflow-y-auto border-outline-gray-2 bg-surface-white focus:outline-none"
		:aria-label="__('Sharing')"
	>
		<div class="flex flex-none items-center justify-between gap-2 px-4 pt-3">
			<h2 class="text-base font-semibold">{{ __("Sharing") }}</h2>
			<Button variant="ghost" icon="x" :label="__('Close (Esc)')" :title="__('Close (Esc)')" @click="emit('close')" />
		</div>
		<p v-if="!access" class="px-4 py-3 text-sm text-ink-gray-5">{{ failed ? __("Sharing could not be loaded") : __("Loading…") }}</p>

		<div v-else class="flex min-h-0 flex-1 gap-x-4 px-4 pb-3" :class="stacked ? 'flex-row' : 'flex-col'">
			<div class="flex min-w-0 flex-col" :class="stacked ? 'min-h-0 flex-1' : 'min-h-40 shrink'">
				<section v-if="access.requests.length" class="mb-3 max-h-[60%] flex-none overflow-y-auto rounded bg-surface-gray-1 px-3 py-2">
					<div v-for="{ request, text, choices } in requests" :key="request.name" class="py-1.5">
						<p class="break-words text-sm font-medium">{{ text }}</p>
						<p v-if="request.reason" class="whitespace-pre-line break-words text-sm text-ink-gray-7">{{ request.reason }}</p>
						<div class="mt-1.5 flex flex-wrap gap-1.5">
							<Button
								v-for="choice in choices"
								:key="choice.decision"
								:variant="choice.variant"
								:loading="busy === `${choice.decision}:${request.name}`"
								:disabled="Boolean(busy)"
								@click="emit('decide', request, choice.decision)"
							>
								{{ __(choice.label) }}
							</Button>
						</div>
					</div>
					<p class="pt-1 text-xs text-ink-gray-6">
						{{ __("Approve shows title, place and description. Private and confidential appointments show as “Busy”.") }}
					</p>
				</section>

				<h3 class="flex-none text-sm font-medium">{{ __("Who sees my calendar") }}</h3>
				<p v-if="access.reason" class="py-1 text-sm text-ink-gray-6">
					{{ access.reason === "not_connected" ? __("Connect your calendar to share it.") : __("Mailcow is not answering. Please try again later.") }}
				</p>
				<template v-else>
					<label class="flex flex-none cursor-pointer items-center justify-between gap-3 py-1.5">
						<span class="min-w-0">
							<span class="block text-sm">{{ __("All colleagues can see when I'm busy") }}</span>
							<span class="block text-xs text-ink-gray-6">{{ __("Date and time only, without titles") }}</span>
						</span>
						<Switch
							class="flex-none"
							:model-value="access.share_busy_times"
							:disabled="Boolean(busy)"
							:aria-label="__('All colleagues can see when I\'m busy')"
							@update:model-value="emit('busy-times', $event)"
						/>
					</label>
					<p v-if="everyoneText(access.everyone)" class="mb-1 flex-none rounded bg-surface-amber-1 px-2 py-1.5 text-xs text-ink-gray-8">
						{{ everyoneText(access.everyone) }}
						<a v-if="access.sogo_url" :href="access.sogo_url" target="_blank" rel="noopener" class="underline">{{ __("Change in SOGo") }}</a>
					</p>
					<ul class="min-h-0 overflow-y-auto">
						<li v-for="share in access.shares" :key="share.person" class="flex min-h-9 items-center gap-2 py-1">
							<UserAvatar :name="share.person" :label="share.full_name" :image="share.image" />
							<span class="min-w-0 flex-1">
								<span class="block truncate text-sm" :title="share.person">{{ share.full_name }}</span>
								<span class="block text-xs text-ink-gray-6">{{ shareText(share) }}</span>
							</span>
							<Button
								v-if="share.set_by === 'request'"
								:label="__('Withdraw access for {0}', [share.full_name])"
								:loading="busy === `withdraw:${share.person}`"
								:disabled="Boolean(busy)"
								@click="emit('withdraw', share)"
							>
								{{ __("Withdraw") }}
							</Button>
							<Button
								v-else-if="share.set_by === 'sogo' && access.sogo_url"
								variant="ghost"
								:link="access.sogo_url"
								:title="__('This share was made in SOGo and is changed there')"
							>
								{{ __("Change in SOGo") }}
							</Button>
						</li>
						<li v-if="!access.shares.length && !everyoneText(access.everyone)" class="py-1 text-sm text-ink-gray-5">{{ __("Nobody yet") }}</li>
					</ul>
				</template>
				<!-- Teams and departments I decide about (#2482): whom I let in, members see it anyway. -->
				<section v-for="group in groupsWithShares(access)" :key="group.calendar" class="mt-3 flex-none" data-testid="group-shares">
					<h3 class="break-words text-sm font-medium">{{ __("Who sees the calendar of {0}", [group.full_name]) }}</h3>
					<p class="text-xs text-ink-gray-6">{{ __("And all its members") }}</p>
					<ul>
						<li v-for="share in group.shares" :key="share.person" class="flex min-h-9 items-center gap-2 py-1">
							<UserAvatar :name="share.person" :label="share.full_name" :image="share.image" />
							<span class="min-w-0 flex-1">
								<span class="block truncate text-sm" :title="share.person">{{ share.full_name }}</span>
								<span class="block text-xs text-ink-gray-6">{{ shareText(share) }}</span>
							</span>
							<Button
								:label="__('Withdraw access for {0}', [share.full_name])"
								:loading="busy === `withdraw:${group.calendar}:${share.person}`"
								:disabled="Boolean(busy)"
								@click="emit('withdraw', share, group.calendar)"
							>
								{{ __("Withdraw") }}
							</Button>
						</li>
					</ul>
				</section>
			</div>

			<section class="flex min-w-0 flex-1 flex-col" :class="stacked ? 'min-h-0' : 'mt-3 min-h-60 border-t border-outline-gray-2 pt-3'">
				<h3 class="flex-none text-sm font-medium">{{ __("Calendars of colleagues") }}</h3>
				<div class="grid flex-none grid-cols-2 gap-2 py-1.5">
					<TextInput v-model="query" type="search" :placeholder="__('Search')" :aria-label="__('Search colleagues')" />
					<TextInput v-model="reason" maxlength="500" :placeholder="__('Reason (optional)')" :aria-label="__('Reason for your next request (optional)')" />
				</div>
				<label class="flex flex-none cursor-pointer items-center gap-2 pb-1 text-sm">
					<input v-model="showMine" type="checkbox" class="rounded-sm border-outline-gray-4 bg-surface-white" />
					{{ __("When I ask, also show them mine") }}
				</label>
				<ul class="min-h-0 overflow-y-auto">
					<li v-for="calendar in calendars" :key="calendar.calendar" class="flex min-h-9 items-center gap-2 py-1">
						<UserAvatar :name="calendar.calendar" :label="calendar.full_name" :image="calendar.image || ''" />
						<span class="min-w-0 flex-1">
							<span class="block truncate text-sm" :title="calendar.calendar">{{ calendar.full_name }}</span>
							<span class="block text-xs text-ink-gray-6">{{ calendar.kind ? `${__(calendar.kind)} · ${calendarText(calendar)}` : calendarText(calendar) }}</span>
						</span>
						<Badge v-if="calendar.requested" :label="__('Asked')" variant="subtle" />
						<Button
							v-else-if="askLabel(calendar)"
							:loading="busy === `ask:${calendar.calendar}`"
							:disabled="Boolean(busy)"
							:title="__('Ask {0}', [calendar.full_name])"
							@click="ask(calendar)"
						>
							{{ askLabel(calendar) }}
						</Button>
					</li>
					<li v-if="!calendars.length" class="py-1 text-sm text-ink-gray-5">{{ __("Nobody found") }}</li>
				</ul>
			</section>
		</div>
	</aside>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from "vue"
import { Badge, Button, Switch, TextInput } from "frappe-ui"
import UserAvatar from "@spa/components/UserAvatar.vue"
import { __ } from "@spa/utils/i18n.js"
import { askLabel, calendarText, everyoneText, groupsWithShares, matches, requestRow, shareText } from "./sharing.js"

const props = defineProps({
	/** as phamos.api.calendar_access.my_access returns it, null while it loads */
	access: { type: Object, default: null },
	failed: { type: Boolean, default: false },
	/** what is being done, "<action>:<whom>"; one thing at a time */
	busy: { type: String, default: "" },
	/** below the week, in its full width */
	stacked: { type: Boolean, default: false },
})
// decide: (request, "details" | "busy" | "decline"); withdraw: (share, calendar of a team or nothing); ask: (calendar, { reason, showMine }, done)
const emit = defineEmits(["close", "decide", "withdraw", "busy-times", "ask"])

const requests = computed(() => props.access.requests.map((request) => ({ request, ...requestRow(request, props.access) })))

const query = ref("")
const reason = ref("")
const showMine = ref(false)
const calendars = computed(() => props.access.calendars.filter((calendar) => matches(calendar, query.value)))

function ask(calendar) {
	emit("ask", calendar, { reason: reason.value, showMine: showMine.value }, () => (reason.value = ""))
}

// The keyboard goes on inside the panel, also when the button just used is gone.
const root = ref(null)
const takeFocus = () => root.value?.focus({ preventScroll: true })
onMounted(takeFocus)
watch(
	() => props.access,
	async () => {
		await nextTick()
		if (document.activeElement === document.body) takeFocus()
	}
)
</script>
