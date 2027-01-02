<template>
	<!-- One chapter and its GitLab milestones as lines with the same columns (#2616): dates, burn-up,
	     closed of all issues, hours. A click on a line opens its details below the list; the next
	     line swaps them in place, so the lines work like tabs. -->
	<div>
		<div v-for="line in lines" :key="line.key" class="ms-row ms-line" :class="{ 'ms-chapter': line.isHead, 'ms-open': openKey === line.key }">
			<div class="ms-name">
				<span class="flex min-w-0 gap-2">
					<span v-if="line.place" class="tabular-nums text-ink-gray-5">{{ line.place }}.</span>
					<button
						v-if="line.target"
						type="button"
						class="ms-button text-left text-ink-gray-9"
						:class="{ 'font-semibold': line.isHead }"
						:aria-expanded="openKey === line.key"
						:aria-controls="panelId"
						:data-line="line.key"
						@click="$emit('toggle', line.key, $event.currentTarget)"
						@keydown.down.prevent="move(line, 1)"
						@keydown.up.prevent="move(line, -1)"
					>
						{{ line.title }}
					</button>
					<span v-else class="font-semibold text-ink-gray-9">{{ line.title }}</span>
				</span>
				<slot v-if="line.isHead" name="head" />
				<span v-if="!line.isHead && line.state === 'closed'" class="ms-tag">{{ __("Closed") }}</span>
				<span v-if="isInternal && line.hidden_from_customer" class="ms-tag relative z-10" :title="__('Not shown to the customer: its GitLab project is not linked to this implementation.')">{{ __("Internal") }}</span>
			</div>
			<span class="ms-dates" :class="line.late ? 'text-ink-red-4' : 'text-ink-gray-6'" :title="line.late ? __('Past its due date') : undefined">{{ dates(line) }}</span>
			<span class="ms-curve"><BurnUpSparkline v-if="line.points?.length" :points="line.points" :today="curves.today" /></span>
			<span class="ms-closed text-ink-gray-9" :title="line.all ? __('{0} of {1} issues closed', [line.closed, line.all]) : undefined">
				{{ line.all ? __("{0} of {1}", [line.closed, line.all]) : "—" }}
			</span>
			<span class="ms-hours"><HoursNote v-if="line.hours" class="text-xs" :of="line.hours" /></span>
		</div>
		<div v-if="openLine" :id="panelId" class="border-t border-outline-gray-1" role="region" :aria-label="openLine.title">
			<BurnUpDetails :implementation="implementation" :line="openLine" />
		</div>
	</div>
</template>

<script setup>
import { computed, useId } from "vue"
import dayjs from "dayjs"
import { __ } from "@spa/utils/i18n.js"
import BurnUpDetails from "./BurnUpDetails.vue"
import BurnUpSparkline from "./BurnUpSparkline.vue"
import HoursNote from "./HoursNote.vue"
import { isLate, totals } from "../utils/milestones.js"

const props = defineProps({
	implementation: { type: String, required: true },
	/** a chapter of get_milestones; null for the milestones in no chapter */
	chapter: { type: Object, default: null },
	milestones: { type: Array, required: true },
	/** the answer of get_burn_ups; null while it loads */
	curves: { type: Object, default: null },
	/** place of an open chapter in the order (#2552) */
	place: { type: Number, default: null },
	isInternal: { type: Boolean, default: false },
	/** key of the line whose details are open, of any chapter */
	openKey: { type: String, default: null },
})
const emit = defineEmits(["toggle"])

const panelId = useId()

const lines = computed(() => {
	const { chapter, milestones, curves } = props
	const sum = totals(milestones)
	const head = {
		key: chapter ? `chapter:${chapter.name}` : "others",
		isHead: true,
		title: chapter ? chapter.title : __("Not in a chapter"),
		place: props.place,
		start: chapter?.planned_start,
		end: chapter?.target_date,
		closed: sum.closed,
		all: sum.open + sum.closed,
		points: chapter && curves?.chapters[chapter.name],
		hours: chapter && (chapter.estimate_to || chapter.hours_spent) ? chapter : null,
		inChapter: Boolean(chapter),
		target: chapter && milestones.length ? { chapter: chapter.name } : null,
	}
	return [
		head,
		...milestones.map((m, index) => ({
			key: `milestone:${m.name}`,
			title: m.title,
			state: m.state,
			hidden_from_customer: m.hidden_from_customer,
			web_url: m.web_url,
			// the open ones come first, in their order
			place: chapter?.open && m.state !== "closed" ? index + 1 : null,
			start: m.start_date,
			end: m.due_date,
			late: isLate(m),
			closed: m.closed,
			all: m.open + m.closed,
			points: curves?.milestones[m.name],
			// only phamos sees the hours per milestone (#2553)
			hours: props.isInternal && (m.estimate_to || m.hours_spent) ? m : null,
			inChapter: Boolean(chapter),
			target: { milestone: m.name },
		})),
	]
})
const openLine = computed(() => lines.value.find((line) => line.target && line.key === props.openKey))

// With the details open, the arrow keys go on to the next line; otherwise they only move the focus
function move(line, direction) {
	const usable = lines.value.filter((l) => l.target)
	const next = usable[usable.indexOf(line) + direction]
	if (!next) return
	const button = document.querySelector(`[data-line="${CSS.escape(next.key)}"]`)
	button?.focus()
	if (openLine.value) emit("toggle", next.key, button)
}

function formatDate(value) {
	return value ? dayjs(value).format("D MMM YYYY") : "—"
}

// one dash when a line has neither date
function dates({ start, end }) {
	return start || end ? `${formatDate(start)} – ${formatDate(end)}` : "—"
}
</script>

<style>
/* Shared with the column titles in Milestones.vue. The list measures itself (.ms-list), not the
   window: with a panel docked beside it, it can be narrow on a wide screen. */
.ms-list {
	container-type: inline-size;
}
.ms-row {
	display: grid;
	grid-template-columns: minmax(0, 1fr) 11.5rem 6rem 4.5rem 9.5rem;
	align-items: center;
	column-gap: 1rem;
	padding: 0.4rem 1rem;
	font-size: 0.875rem;
}
.ms-row.ms-titles {
	font-size: 0.75rem;
}
.ms-line {
	position: relative;
	min-height: 2.6rem;
}
.ms-line + .ms-line {
	border-top: 1px solid var(--outline-gray-1);
}
.ms-line:has(.ms-button):hover {
	background: var(--surface-gray-1);
}
.ms-line.ms-open {
	background: var(--surface-gray-2);
}
.ms-line:first-child {
	border-radius: 0.5rem 0.5rem 0 0;
}
.ms-line:has(.ms-button:focus-visible) {
	outline: 2px solid var(--outline-gray-4);
	outline-offset: -2px;
}
/* the whole line is the button's click area */
.ms-button::after {
	content: "";
	position: absolute;
	inset: 0;
}
.ms-button:focus-visible {
	outline: none;
}
.ms-name {
	display: flex;
	min-width: 0;
	flex-wrap: wrap;
	align-items: center;
	gap: 0.15rem 0.5rem;
}
.ms-line:not(.ms-chapter) .ms-name {
	padding-left: 1rem;
}
.ms-tag {
	border-radius: 0.25rem;
	background: var(--surface-gray-2);
	padding: 0.125rem 0.375rem;
	font-size: 0.75rem;
	color: var(--ink-gray-6);
}
.ms-dates,
.ms-closed {
	white-space: nowrap;
	font-variant-numeric: tabular-nums;
}
.ms-dates {
	font-size: 0.75rem;
}
.ms-closed {
	text-align: right;
}
@container (max-width: 47rem) {
	.ms-titles {
		display: none;
	}
	.ms-row {
		grid-template-columns: minmax(0, 1fr) auto;
		row-gap: 0.25rem;
	}
	.ms-name {
		order: 1;
	}
	.ms-closed {
		order: 2;
	}
	.ms-dates {
		order: 3;
		white-space: normal;
	}
	.ms-curve {
		order: 4;
	}
	.ms-hours {
		order: 5;
		grid-column: 1 / -1;
	}
	.ms-line:not(.ms-chapter) :is(.ms-dates, .ms-hours) {
		padding-left: 1rem;
	}
	.ms-hours:empty {
		display: none;
	}
}
/* a phone with the sidebar open */
@container (max-width: 15rem) {
	.ms-row {
		grid-template-columns: minmax(0, 1fr);
	}
	.ms-closed {
		text-align: left;
	}
	.ms-line:not(.ms-chapter) :is(.ms-closed, .ms-curve) {
		padding-left: 1rem;
	}
}
</style>
