<template>
	<!-- What is left of today in my own calendar (#2491). It loads after the dialog is open. -->
	<section class="space-y-1" data-testid="my-appointments">
		<div class="flex items-center gap-2 text-xs text-ink-gray-5">
			<span class="flex-1 font-medium">{{ __("Appointments") }}</span>
			<span v-if="data?.available" data-testid="free-until">{{ freeText }}</span>
		</div>
		<p v-if="!data" class="text-xs text-ink-gray-5">{{ __("Loading…") }}</p>
		<p v-else-if="!data.available" class="text-xs text-ink-gray-5">
			{{ data.reason === "not_connected" ? __("Your calendar is not connected.") : __("Your calendar does not answer right now.") }}
		</p>
		<ul v-else class="space-y-0.5">
			<li v-for="(row, index) in shown" :key="index" class="flex items-center gap-2 py-0.5" data-testid="my-appointment">
				<span class="w-12 flex-shrink-0 text-xs tabular-nums text-ink-gray-6">{{ row.all_day ? __("all day") : clockTime(new Date(row.start)) }}</span>
				<span class="min-w-0 flex-1 truncate" :title="row.title">{{ row.title || __("(No title)") }}</span>
				<span v-if="!row.all_day" class="flex-shrink-0 text-xs text-ink-gray-5">{{ formatMinutes((new Date(row.end) - new Date(row.start)) / 1000) }}</span>
			</li>
		</ul>
		<p v-if="data?.rows.length > shown.length" class="text-xs text-ink-gray-5">{{ __("and {0} more", [data.rows.length - shown.length]) }}</p>
	</section>
</template>

<script setup>
import { computed, onMounted, ref } from "vue"
import { call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { formatMinutes } from "@spa/utils/timerClock.js"
import { clockTime } from "../utils/ophiceTime.js"
import { freeUntil } from "../utils/today.js"

const ROWS = 6
const data = ref(null)
const shown = computed(() => (data.value?.rows || []).slice(0, ROWS))
const freeText = computed(() => {
	const { kind, until } = freeUntil(data.value.rows)
	if (kind === "busy") return __("busy until {0}", [clockTime(until)])
	return kind === "free" ? __("free until {0}", [clockTime(until)]) : __("nothing more today")
})

onMounted(async () => {
	try {
		data.value = await call("phamos.api.ophice_today.get_appointments")
	} catch {
		data.value = { available: false, reason: "unreachable", rows: [] }
	}
})
</script>
