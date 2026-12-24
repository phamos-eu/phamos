<template>
	<!--
		The ToDo piles in the personal spaces (#2498): how much work lies with whom, to look at only.
		Four stacks by urgency: the number on top is all of them, at most 99 ToDos lie below it, the
		rest is in the boxes, each size in its own colour. Numbers only, no texts. The server decides whose numbers I get (Ophice Settings).
	-->
	<div class="pointer-events-none absolute inset-0" data-testid="pile-layer">
		<div
			v-for="pile in shown"
			:key="pile.name"
			class="ophice-pile absolute"
			:style="pile.style"
			role="img"
			:aria-label="summaryOf(pile)"
			data-testid="todo-pile"
		>
			<div class="ophice-pile__stacks">
				<!-- The numbers' meaning on hover. A press still pans the map, a right click still walks. -->
				<div v-for="column in pile.columns" :key="column.key" class="ophice-pile__stack pointer-events-auto" :title="titleOf(column, pile)">
					<span v-if="pile.labelled" class="ophice-pile__label">{{ LABELS[column.key] }}</span>
					<span
						class="ophice-pile__lid tabular-nums"
						:class="{ 'ophice-pile__lid--empty': !column.all, 'ophice-pile__lid--late': column.key === 'late' && column.all, 'ophice-pile__lid--alone': !column.count }"
					>
						{{ column.all ? number(column.all) : "" }}
					</span>
					<span v-if="column.count" class="ophice-pile__edges" :style="{ height: `${column.height}px` }" />
				</div>
			</div>
			<div v-if="pile.boxes.length" class="ophice-pile__boxes" data-testid="pile-boxes">
				<span
					v-for="(count, i) in pile.boxes"
					:key="i"
					class="ophice-pile__box pointer-events-auto tabular-nums"
					:class="`ophice-pile__box--${sizeOf(count)}`"
					:style="boxStyle(count)"
					:title="__('Box with {0} ToDos', [number(count)])"
					data-testid="pile-box"
				>
					<span class="ophice-pile__flap" />
					{{ number(count) }}
				</span>
			</div>
		</div>
	</div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, watch } from "vue"
import { useUserRealtime } from "@spa/composables/useUserRealtime.js"
import { __ } from "@spa/utils/i18n.js"
import { loadPiles, piles } from "../pileStore.js"
import { boxLines, pileOf, pileOwner, sizeOf } from "../utils/todoPile.js"

const props = defineProps({
	/** The spaces I see on the map: {name, space_type, owners, x, y, width, height}, in tiles */
	spaces: { type: Array, default: () => [] },
	tile: { type: Number, required: true },
	/** How many people I have met (#2485), -1 without fog: when it changes, I get other numbers */
	known: { type: Number, default: -1 },
})

const LABELS = { late: __("Overdue"), today: __("Due today"), week: __("This week"), other: __("All others") }
const number = (n) => n.toLocaleString()

// --- Sizes (px): they follow the zoom.

const TAG = 26 // the space's name tag above
const PAD = 8
const GAP = 6
const FLAP = 6 // a box's lid, above it
const LABEL_FROM = 64 // a stack this wide has room for its name
const font = computed(() => Math.max(8, Math.min(14, props.tile * 0.4)))
const line = computed(() => Math.round(font.value * 1.6))
const boxHeight = computed(() => Math.round(font.value * 1.8))

function boxPx(count) {
	const high = Math.round(boxHeight.value * { 20: 0.7, 100: 0.8, 500: 0.9, 2000: 1 }[sizeOf(count)])
	return { height: high, width: Math.round(Math.max(high * 1.15, number(count).length * font.value * 0.55 + 6)) }
}
const boxStyle = (count) => ({ height: `${boxPx(count).height}px`, width: `${boxPx(count).width}px` })

const shown = computed(() =>
	props.spaces.flatMap((space) => {
		const counts = piles.byUser[pileOwner(space)]
		return counts ? [layOut(space, pileOf(counts))] : []
	})
)

function layOut(space, pile) {
	const width = space.width * props.tile
	const height = space.height * props.tile
	const sides = Math.max(4, width * 0.08)
	const inner = width - 2 * sides
	const labelled = (inner - 3 * GAP) / 4 >= LABEL_FROM
	const rows = boxLines(pile.boxes.map((count) => boxPx(count).width), inner, GAP)
	const room = height - TAG - PAD - line.value * (labelled ? 2 : 1) - (rows ? rows * (boxHeight.value + FLAP) + GAP : 0)
	return {
		...pile,
		name: space.name,
		labelled,
		// One line for three ToDos, below the lid with their number.
		columns: pile.columns.map((column) => ({ ...column, height: Math.max(3, Math.min(room, Math.ceil(column.count / 3) * 3)) })),
		style: {
			left: `${space.x * props.tile}px`,
			top: `${space.y * props.tile}px`,
			width: `${width}px`,
			height: `${height}px`,
			padding: `${TAG}px ${sides}px ${PAD}px`,
			fontSize: `${font.value}px`,
			"--line": `${line.value}px`,
		},
	}
}

// --- The words behind the numbers

const titleOf = (column, pile) => __("{0}: {1} of {2} open ToDos", [LABELS[column.key], number(column.all), number(pile.total)])
function summaryOf(pile) {
	const [late, today, week] = pile.columns.map((column) => number(column.all))
	return __("{0} open ToDos: {1} overdue, {2} due today, {3} due this week", [number(pile.total), late, today, week])
}

// --- When it is read: my own changes at once, everyone else's every few minutes.

const EVERY_MS = 5 * 60 * 1000
const SOON_MS = 2000
let timer = null
let soon = null
onMounted(() => {
	loadPiles({ maxAge: 60 * 1000 })
	timer = setInterval(() => !document.hidden && loadPiles(), EVERY_MS)
})
onBeforeUnmount(() => {
	clearInterval(timer)
	clearTimeout(soon)
})
useUserRealtime("cockpit_todos_changed", () => loadPiles(), { debounceMs: SOON_MS })
// Another space on the map, or I have met someone: their pile comes with it. Not at once: walking
// can uncover several spaces, and the server first has to keep whom I met.
watch([() => props.spaces.map(pileOwner).filter(Boolean).sort().join(), () => props.known], () => {
	clearTimeout(soon)
	soon = setTimeout(() => loadPiles(), SOON_MS)
})
</script>

<style scoped>
.ophice-pile {
	box-sizing: border-box;
	display: flex;
	flex-direction: column;
	justify-content: flex-end;
	gap: 6px;
	overflow: hidden;
	line-height: var(--line);
	color: var(--ink-gray-8);
}
.ophice-pile__stacks {
	display: grid;
	grid-template-columns: repeat(4, minmax(0, 1fr));
	align-items: end;
	gap: 6px;
}
.ophice-pile__label {
	display: block;
	height: var(--line);
	overflow: hidden;
	text-overflow: ellipsis;
	white-space: nowrap;
	text-align: center;
	color: var(--ink-gray-6);
}
.ophice-pile__lid {
	display: block;
	box-sizing: border-box;
	height: var(--line);
	border: 1px solid var(--outline-gray-3);
	border-radius: 3px 3px 0 0;
	background: var(--surface-white);
	text-align: center;
	line-height: calc(var(--line) - 2px);
}
.ophice-pile__lid--late {
	border-top: 2px solid var(--ink-red-3);
	line-height: calc(var(--line) - 3px);
}
.ophice-pile__lid--empty {
	border-style: dashed;
	background: transparent;
}
/* Nothing lies below: there is none, or all of them are in the boxes. */
.ophice-pile__lid--alone {
	border-radius: 3px;
}
.ophice-pile__edges {
	display: block;
	box-sizing: border-box;
	border: 1px solid var(--outline-gray-3);
	border-top: 0;
	background: repeating-linear-gradient(to bottom, var(--surface-white) 0 2px, var(--outline-gray-3) 2px 3px);
}
.ophice-pile__boxes {
	display: flex;
	flex-shrink: 0;
	flex-wrap: wrap;
	align-items: flex-end;
	gap: 6px;
	padding-top: 6px;
}
.ophice-pile__box {
	position: relative;
	display: flex;
	box-sizing: border-box;
	flex-shrink: 0;
	align-items: center;
	justify-content: center;
	border: 1px solid var(--box-edge);
	border-radius: 2px;
	background: var(--box);
	font-size: 0.9em;
	line-height: 1;
	color: var(--box-ink);
}
/* A colour for each size, darker the more is in it. Not red: that is what is overdue. */
.ophice-pile__box--20 {
	--box: #f7dc6f;
	--box-lid: #ecc94b;
	--box-edge: #a87f12;
	--box-ink: #3d2e05;
}
.ophice-pile__box--100 {
	--box: #f2a65a;
	--box-lid: #e08e3c;
	--box-edge: #9a5312;
	--box-ink: #3b1e04;
}
.ophice-pile__box--500 {
	--box: #dc7fae;
	--box-lid: #c96498;
	--box-edge: #86325c;
	--box-ink: #36071f;
}
.ophice-pile__box--2000 {
	--box: #7a52c0;
	--box-lid: #653fa9;
	--box-edge: #432478;
	--box-ink: #ffffff;
}
.ophice-pile__flap {
	position: absolute;
	top: -5px;
	right: -3px;
	left: -3px;
	height: 6px;
	border: 1px solid var(--box-edge);
	border-radius: 2px;
	background: var(--box-lid);
}
</style>
