<template>
	<!-- One person's day at a glance in the dialog on their chip (#2481): how free they are now, their
	     busy hours from 08:00 to 18:00, and their week with one click. Its height is always the same,
	     so nothing in the dialog moves while the calendar loads. -->
	<div class="flex h-12 flex-col justify-between px-1.5 pb-2" data-testid="calendar-strip">
		<div class="flex h-7 items-center gap-2">
			<span class="min-w-0 flex-1 truncate" :class="row.available ? 'text-ink-gray-9' : 'text-ink-gray-6'" :title="text" role="status">{{ text }}</span>
			<Button
				v-if="row.reason === 'not_connected'"
				size="sm"
				variant="subtle"
				:loading="connecting"
				data-testid="strip-connect"
				@click="connect"
			>
				{{ __("Connect my calendar") }}
			</Button>
			<Button
				v-else-if="row.level === 'none' && askLabel(row)"
				size="sm"
				variant="subtle"
				:loading="Boolean(asking)"
				:title="__('Ask {0}', [person.full_name])"
				data-testid="strip-ask"
				@click="askFor"
			>
				{{ askLabel(row) }}
			</Button>
			<Button v-else-if="row.level !== 'none' && row.reason !== 'no_calendar'" size="sm" variant="subtle" :title="__('Show the week')" data-testid="strip-calendar" @click="emit('open')">
				<template #prefix><FeatherIcon name="calendar" class="h-3.5 w-3.5" /></template>
				{{ __("Calendar") }}
			</Button>
		</div>
		<div
			class="relative h-2 overflow-hidden rounded-sm"
			:class="row.available ? 'bg-surface-gray-2' : ''"
			:title="row.available ? __('08:00 to 18:00 today') : undefined"
			aria-hidden="true"
		>
			<template v-if="row.available">
				<span
					v-for="part in parts"
					:key="`${part.left} ${part.width}`"
					class="absolute inset-y-0"
					:style="{ left: `${part.left}%`, width: `${part.width}%`, background: 'var(--chart-series-2)' }"
					data-testid="strip-busy"
				/>
				<span v-if="nowAt !== null" class="absolute inset-y-0 w-0.5 bg-surface-red-5" :style="{ left: `${nowAt}%` }" />
			</template>
		</div>
	</div>
</template>

<script setup>
import { computed, getCurrentInstance, onBeforeUnmount, ref } from "vue"
import { Button, call, FeatherIcon } from "frappe-ui"
import { toIso } from "@spa/configurator/weeks.js"
import { spanOf } from "@spa/calendar/edit.js"
import { weekOf } from "@spa/calendar/layout.js"
import { statusText } from "@spa/calendar/people.js"
import { askLabel } from "@spa/calendar/sharing.js"
import { usePeopleCalendars } from "@spa/calendar/usePeopleCalendars.js"
import { getFirstDayOfWeekIndex, nowAsUserDate } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import { notify } from "@spa/utils/notify.js"
import { minuteOfDay } from "@spa/utils/timelineLayout.js"
import { busyParts, onStrip, stripText } from "../utils/calendarStrip.js"

const props = defineProps({
	/** { user, full_name } */
	person: { type: Object, required: true },
})
const emit = defineEmits(["open"])

const now = ref(nowAsUserDate())
const clock = setInterval(() => (now.value = nowAsUserDate()), 20000)
onBeforeUnmount(() => clearInterval(clock))
const today = computed(() => toIso(now.value))

// The whole week at once: the card that "Calendar" opens then has it already.
const { rows, asking, ask, refresh } = usePeopleCalendars({
	call,
	socket: getCurrentInstance()?.appContext.config.globalProperties.$socket,
	calendars: computed(() => [props.person.user]),
	days: computed(() => weekOf(today.value, getFirstDayOfWeekIndex())),
})
const row = computed(() => rows.value[0])
const items = computed(() => row.value.entries.map((entry) => ({ entry, ...spanOf(entry) })))
const parts = computed(() => busyParts(items.value, today.value))
const nowAt = computed(() => onStrip(minuteOfDay(now.value)))
const text = computed(() => {
	if (!row.value.available) return row.value.requested ? __("Asked for access") : statusText(row.value)
	return stripText(items.value, now.value, row.value.complete)
})

async function askFor() {
	try {
		await ask(props.person.user)
	} catch (e) {
		notify.error(__("That did not work"), e?.messages?.[0] || "")
	}
}

const connecting = ref(false)
async function connect() {
	connecting.value = true
	try {
		await call("phamos.api.shared_calendar.connect_my_calendar")
		refresh()
	} catch (e) {
		notify.error(__("Could not connect your calendar"), e?.messages?.[0] || "")
	} finally {
		connecting.value = false
	}
}
</script>
