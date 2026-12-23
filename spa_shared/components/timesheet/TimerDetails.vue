<template>
	<!-- What the running timer is about: in a popover in the cockpits, below the timer in Ophice's menu. -->
	<div class="space-y-2 text-sm">
		<div class="font-medium text-ink-gray-9">{{ session.project_name }}</div>
		<div class="text-ink-gray-7">{{ session.goal }}</div>
		<div v-if="session.task_subject" class="text-xs text-ink-gray-5">{{ __("Task: {0}", [session.task_subject]) }}</div>
		<div v-if="session.gitlab_issue_title" class="text-xs text-ink-gray-5">{{ __("Issue: {0}", [session.gitlab_issue_title]) }}</div>
		<div class="flex justify-between text-xs text-ink-gray-6">
			<span>{{ __("Started {0} · {1} worked", [formatTime(session.from_time), formatMinutes(elapsed)]) }}</span>
			<span :class="over ? 'text-ink-red-4' : ''">{{ budget }}</span>
		</div>
		<div v-if="session.state === 'paused'" class="text-xs text-ink-amber-4">
			{{ __("Break: {0}, {1} so far", [session.break_goal || __("break"), breakText]) }}
		</div>
		<button type="button" class="text-xs text-ink-gray-5 hover:underline" @click="openDesk(session.desk_url)">
			{{ __("Open the record in Desk") }} ↗
		</button>
	</div>
</template>

<script setup>
import { computed } from "vue"
import { openDesk } from "@spa/utils/appWindow.js"
import { formatTime as formatTimeFull } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import { budgetText, formatMinutes, isOverBudget } from "@spa/utils/timerClock.js"

const props = defineProps({
	session: { type: Object, required: true },
	/** Seconds worked, live */
	elapsed: { type: Number, default: 0 },
	breakText: { type: String, default: "" },
})

const formatTime = (value) => formatTimeFull(value).slice(0, 5)
const budget = computed(() => budgetText(props.session, props.elapsed))
const over = computed(() => isOverBudget(props.session, props.elapsed))
</script>
