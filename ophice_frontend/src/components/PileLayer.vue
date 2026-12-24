<template>
	<!--
		The ToDo piles in the personal spaces (#2498): how much work still lies in front of whom, to
		look at only. One pile of paper per kind, side by side like kanban columns, with a sheet for
		each of the first 20 ToDos. All others are in boxes, each size in its own colour. No texts and
		no total: it should not overwhelm. The server decides whose piles I get (Ophice Settings).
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
			<div class="ophice-pile__columns">
				<!-- A press on a pile still pans the map, a right click still walks. -->
				<div v-for="column in pile.columns" :key="column.key" class="ophice-pile__column pointer-events-auto" :title="LABELS[column.key]">
					<div class="ophice-pile__sheets" :class="`ophice-pile__sheets--${column.key}`" :style="{ height: `${column.height}px` }">
						<span v-for="i in column.count" :key="i" class="ophice-pile__sheet" :style="sheetStyle(i, pile.step)" data-testid="pile-sheet" />
						<span v-if="column.count" class="ophice-pile__count tabular-nums" :style="{ bottom: `${(column.count - 1) * pile.step}px` }">{{ column.count }}</span>
						<span v-else class="ophice-pile__sheet ophice-pile__sheet--none" />
					</div>
					<span v-if="pile.labelled" class="ophice-pile__label">{{ LABELS[column.key] }}</span>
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
import { GROUPS, boxLines, boxesFor, pileOwner, sheetStep, sizeOf } from "../utils/todoPile.js"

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
const LABEL_FROM = 64 // a column this wide has room for its name
const TILT = 3 // how much higher a pile gets because its sheets lie askew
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
		const pile = piles.byUser[pileOwner(space)]
		return pile ? [layOut(space, pile)] : []
	})
)

function layOut(space, pile) {
	const width = space.width * props.tile
	const height = space.height * props.tile
	const sides = Math.max(4, width * 0.05)
	const inner = width - 2 * sides
	const column = (inner - 3 * GAP) / 4
	const labelled = column >= LABEL_FROM
	const boxes = boxesFor(pile.boxed)
	const rows = boxLines(boxes.map((count) => boxPx(count).width), inner, GAP)
	const room = height - TAG - PAD - TILT - (labelled ? line.value : 0) - (rows ? rows * (boxHeight.value + FLAP) + GAP : 0)
	const sheet = Math.max(12, Math.min(column * 0.85, props.tile * 2))
	const sheetHeight = Math.min(sheet * 0.72, Math.max(8, room))
	const step = sheetStep(Math.max(...GROUPS.map((key) => pile[key])), sheet, sheetHeight, room)
	return {
		name: space.name,
		boxes,
		labelled,
		step,
		columns: GROUPS.map((key) => ({ key, count: pile[key], height: sheetHeight + Math.max(0, pile[key] - 1) * step })),
		style: {
			left: `${space.x * props.tile}px`,
			top: `${space.y * props.tile}px`,
			width: `${width}px`,
			height: `${height}px`,
			padding: `${TAG}px ${sides}px ${PAD}px`,
			fontSize: `${font.value}px`,
			"--line": `${line.value}px`,
			"--sheet-w": `${sheet}px`,
			"--sheet-h": `${sheetHeight}px`,
		},
	}
}

// Each sheet a little higher and a little askew, so the pile looks stacked by hand.
function sheetStyle(i, step) {
	const tilt = ((i * 37) % 7) - 3
	const shift = ((i * 53) % 5) - 2
	return { bottom: `${(i - 1) * step}px`, transform: `translateX(${shift / 2}px) rotate(${tilt / 2}deg)` }
}

function summaryOf(pile) {
	const [late, today, week, other] = pile.columns.map((column) => column.count)
	return __("ToDos on the pile: {0} overdue, {1} due today, {2} due this week, {3} others. Boxes with more: {4}", [late, today, week, other, pile.boxes.length])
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
.ophice-pile__columns {
	display: grid;
	grid-template-columns: repeat(4, minmax(0, 1fr));
	align-items: end;
	gap: 6px;
}
.ophice-pile__column {
	display: flex;
	min-width: 0;
	flex-direction: column;
	align-items: center;
}
.ophice-pile__label {
	max-width: 100%;
	height: var(--line);
	overflow: hidden;
	text-overflow: ellipsis;
	white-space: nowrap;
	color: var(--ink-gray-6);
}
.ophice-pile__sheets {
	--hue: 0;
	--sat: 0%;
	position: relative;
	width: var(--sheet-w);
}
.ophice-pile__sheets--late {
	--sat: 70%;
}
.ophice-pile__sheets--today {
	--hue: 215;
	--sat: 70%;
}
.ophice-pile__sheets--week {
	--hue: 175;
	--sat: 55%;
}
.ophice-pile__sheet {
	position: absolute;
	left: 0;
	box-sizing: border-box;
	width: var(--sheet-w);
	height: var(--sheet-h);
	border: 1px solid hsl(var(--hue) var(--sat) 62%);
	border-radius: 3px;
	background: hsl(var(--hue) var(--sat) 96%);
	box-shadow: 0 1px 2px rgb(0 0 0 / 0.12);
}
.ophice-pile__sheet--none {
	bottom: 0;
	border: 1px dashed var(--outline-gray-3);
	background: transparent;
	box-shadow: none;
}
.ophice-pile__count {
	position: absolute;
	left: 0;
	display: flex;
	width: var(--sheet-w);
	height: var(--sheet-h);
	align-items: center;
	justify-content: center;
	font-size: max(10px, calc(var(--sheet-w) / 4));
	font-weight: 600;
	line-height: 1;
	color: hsl(var(--hue) var(--sat) 30%);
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
