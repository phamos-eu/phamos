<template>
	<!--
		My ToDo pile in my personal space (#2498): four piles by urgency, at most 99 ToDos, the rest
		in boxes next to them. Only I see it. While I stand in my space the piles spread out: the first
		six of each are readable sheets, the others thin edges; pointing at an edge brings it forward.
		A click takes a ToDo (it goes on today's plan, as in the "Today" menu), another puts it back.
		When I walk away the piles close. On a big map a space is small on the screen: then the piles
		spread out past its frame, to a size I can read.
	-->
	<div v-if="shown" class="ophice-pile pointer-events-none absolute" :class="{ 'ophice-pile--open': open, 'ophice-pile--spread': frame.spread }" :style="frameStyle" data-testid="todo-pile" :data-open="open ? '1' : '0'">
		<div v-if="open" class="ophice-pile__line" data-testid="pile-line">
			<button v-if="back" type="button" class="ophice-pile__back pointer-events-auto" data-testid="pile-back" @mousedown.prevent @click.stop="back.run">
				{{ back.label }}
			</button>
			<span class="min-w-0 truncate" :class="{ 'font-medium': pointed }">{{ line }}</span>
		</div>

		<div class="ophice-pile__columns">
			<div v-for="column in columns" :key="column.key" class="ophice-pile__column">
				<div v-if="open && !pile.box" class="ophice-pile__label" :title="labels[column.key].long">
					<span class="min-w-0 flex-1 truncate">{{ labels[column.key].short }}</span>
					<span class="tabular-nums">{{ waitingIn(column) }}</span>
				</div>
				<template v-if="open">
					<button
						v-for="row in column.sheets"
						:key="row.todo"
						type="button"
						class="ophice-pile__sheet pointer-events-auto"
						:class="sheetClass(row)"
						:aria-pressed="stateOf(row) === 'taken'"
						:aria-label="labelOf(row)"
						:aria-disabled="locked || undefined"
						data-testid="pile-sheet"
						@mousedown.prevent
						@pointerenter="pointed = row"
						@pointerleave="pointed = null"
						@focus="pointed = row"
						@blur="pointed = null"
						@click.stop="take(row)"
					>
						<FeatherIcon v-if="stateOf(row)" name="check" class="ophice-pile__check" />{{ row.summary }}
					</button>
					<!-- The edges are one field: a single edge is too thin to hit. -->
					<button
						v-if="column.edges.length"
						type="button"
						class="ophice-pile__edges pointer-events-auto"
						:style="{ height: `${column.edges.length * heights.edge}px`, '--edge': `${heights.edge}px` }"
						:aria-label="edgeLabel(column)"
						data-testid="pile-edges"
						@mousedown.prevent
						@pointermove="onEdges(column, $event)"
						@pointerdown="onEdgesDown(column, $event)"
						@pointerleave="$event.pointerType !== 'touch' && closePeek()"
						@focus="peekAt(column, 0)"
						@blur="closePeek"
						@keydown.down.stop.prevent="peekAt(column, peek.index + 1)"
						@keydown.up.stop.prevent="peekAt(column, peek.index - 1)"
						@keydown.enter.stop.prevent="takePeeked"
						@click.stop="onEdgesClick"
					>
						<span
							v-if="peek.key === column.key"
							class="ophice-pile__sheet ophice-pile__peek"
							:class="sheetClass(column.edges[peek.index])"
							:style="{ top: `${peekTop(column)}px` }"
							data-testid="pile-peek"
						>
							<FeatherIcon v-if="stateOf(column.edges[peek.index])" name="check" class="ophice-pile__check" />{{ column.edges[peek.index].summary }}
						</span>
					</button>
				</template>
				<div v-else class="ophice-pile__closed" :class="{ 'ophice-pile__closed--empty': !waitingIn(column) }" :title="`${labels[column.key].long}: ${waitingIn(column)}`">
					<span class="ophice-pile__lid tabular-nums">{{ waitingIn(column) || "" }}</span>
					<span class="ophice-pile__edges" :style="{ height: `${closedHeight(column)}px`, '--edge': '3px' }" />
				</div>
			</div>
		</div>

		<div v-if="boxes.length" class="ophice-pile__boxes" data-testid="pile-boxes">
			<component
				:is="open ? 'button' : 'span'"
				v-for="box in boxes"
				:key="box.start"
				:type="open ? 'button' : undefined"
				class="ophice-pile__box tabular-nums"
				:class="[`ophice-pile__box--${sizeOf(box.count)}`, { 'pointer-events-auto': open, 'ophice-pile__box--open': (pile.opening ?? pile.box?.start) === box.start }]"
				:style="boxSize(box)"
				:title="rangeOf(box)"
				:aria-label="__('Box with {0} ToDos', [box.count])"
				data-testid="pile-box"
				@mousedown.prevent
				@click.stop="open && pick(box)"
			>
				<span class="ophice-pile__flap" />
				{{ number(box.count) }}
			</component>
		</div>
	</div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from "vue"
import { FeatherIcon } from "frappe-ui"
import { useUserRealtime } from "@spa/composables/useUserRealtime.js"
import { formatDate } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import { notify } from "@spa/utils/notify.js"
import { closeBox, closeBoxes, loadPile, openBox, pile, stateOf, takeOrPutBack } from "../pileStore.js"
import { today } from "../todayStore.js"
import { PILE, boxLines, boxesFor, edgeAt, pileColumns, pileFrame, pileHeights, sizeOf, splitBox } from "../utils/todoPile.js"

const props = defineProps({
	/** My personal space: {x, y, width, height} in tiles */
	space: { type: Object, required: true },
	tile: { type: Number, required: true },
	/** The map's size in tiles, and its width on the screen (px) */
	cols: { type: Number, required: true },
	rows: { type: Number, required: true },
	viewWidth: { type: Number, default: 0 },
	/** I stand in it */
	open: { type: Boolean, default: false },
})

const labels = {
	late: { short: __("Left over, overdue"), long: __("Left over from your last plan, and overdue") },
	today: { short: __("Due today"), long: __("Due today") },
	week: { short: __("This week"), long: __("Due this week") },
	other: { short: __("All others"), long: __("All others, important ones first") },
}

const shown = computed(() => pile.loaded && (pile.rows.length > 0 || pile.total > 0))
const locked = computed(() => pile.closed || today.closed)
const columns = computed(() => pileColumns(props.open && pile.box ? pile.box.rows : pile.rows, Boolean(props.open && pile.box)))
const waitingIn = (column) => [...column.sheets, ...column.edges].filter((row) => !stateOf(row)).length

// --- Sizes: everything follows the piles' place on the screen, so zooming in shows more of each text.

const frame = computed(() => pileFrame(props.space, props.tile, props.open, { cols: props.cols, rows: props.rows }, props.viewWidth))
const font = computed(() => (props.open ? (frame.value.spread ? 12 : Math.max(12, Math.min(14, props.tile * 0.3))) : Math.max(8, Math.min(14, props.tile * 0.4))))
const lineHeight = computed(() => Math.round(font.value * 1.6))
const PAD = 8
const GAP = 6
const FLAP = 6 // a box's lid, above it
// Below the space's name tag, unless the piles cover it.
const top = computed(() => (frame.value.spread ? PAD : 26))
const sides = computed(() => (props.open ? PAD : Math.max(4, frame.value.width * 0.08)))
const frameStyle = computed(() => ({
	left: `${frame.value.left}px`,
	top: `${frame.value.top}px`,
	width: `${frame.value.width}px`,
	height: `${frame.value.height}px`,
	padding: `${top.value}px ${sides.value}px ${PAD}px`,
	fontSize: `${font.value}px`,
	"--line": `${lineHeight.value}px`,
	"--sheet": `${heights.value.sheet}px`,
}))
/** The height for the piles alone, without the lines above them and the boxes below. */
const room = computed(() => {
	const lines = props.open ? lineHeight.value * (pile.box ? 1 : 2) + GAP : 0
	return Math.max(40, frame.value.height - top.value - PAD - lines - boxRows.value * (boxHeight.value + FLAP) - (boxRows.value ? GAP : 0))
})
const heights = computed(() => pileHeights(columns.value, room.value, Math.round(font.value * 1.75)))
// Closed: one line per three ToDos, below the lid with their number.
const closedHeight = (column) => Math.min(Math.max(6, room.value - lineHeight.value), Math.ceil(waitingIn(column) / 3) * 3)

const boxHeight = computed(() => Math.round(font.value * (props.open ? 2.4 : 1.8)))
function boxPx(box) {
	const share = { 20: 0.7, 100: 0.8, 500: 0.9, 2000: 1 }[sizeOf(box.count)]
	const high = Math.round(boxHeight.value * share)
	return { height: high, width: Math.round(Math.max(high * 1.15, number(box.count).length * font.value * 0.55 + 6)) }
}
const boxSize = (box) => ({ height: `${boxPx(box).height}px`, width: `${boxPx(box).width}px` })
const boxRows = computed(() => boxLines(boxes.value.map((box) => boxPx(box).width), frame.value.width - 2 * sides.value, GAP))

// --- The line above the piles: the full text of what I point at, else where I am.

const pointed = ref(null)
const number = (n) => n.toLocaleString()
function textOf(row) {
	if (!row.date) return row.summary
	return `${row.summary} · ${row.overdue ? __("overdue since {0}", [formatDate(row.date)]) : __("due {0}", [formatDate(row.date)])}`
}
const rangeOf = (box) =>
	box.count === 1 ? __("ToDo {0} of {1}", [number(box.start + 1), number(pile.total)]) : __("ToDos {0} to {1} of {2}", [number(box.start + 1), number(box.start + box.count), number(pile.total)])
const line = computed(() => {
	if (pointed.value) return textOf(pointed.value)
	if (locked.value) return __("You have closed the day. Tomorrow you can take ToDos again.")
	if (pile.box) return rangeOf(pile.box)
	if (pile.total <= PILE) return ""
	return __("{0} on the pile, {1} in boxes", [pile.rows.filter((row) => !stateOf(row)).length, number(pile.total - PILE)])
})
const back = computed(() => {
	if (pile.box) return { label: __("Close the box"), run: closeBox }
	if (pile.inside.length) return { label: __("All boxes"), run: closeBoxes }
	return null
})
function labelOf(row) {
	const state = stateOf(row)
	if (state === "done") return __("Done: {0}", [row.summary])
	return state ? __("Put back: {0}", [textOf(row)]) : __("Take: {0}", [textOf(row)])
}
const sheetClass = (row) => {
	const state = stateOf(row)
	return { "ophice-pile__sheet--taken": state === "taken", "ophice-pile__sheet--done": state === "done", "ophice-pile__sheet--overdue": row.overdue && !state, "ophice-pile__sheet--locked": locked.value }
}

async function take(row) {
	if (locked.value) return
	try {
		await takeOrPutBack(row)
	} catch (e) {
		notify.error(e?.messages?.[0] || e?.message || __("That did not work."))
	}
}

// --- The edges: pointing at one brings its sheet forward. A finger brings it forward with the first
// tap and takes it with a second one on the sheet.

const peek = reactive({ key: "", index: -1 })
function peekAt(column, index) {
	const last = column.edges.length - 1
	Object.assign(peek, { key: column.key, index: Math.max(0, Math.min(last, index)) })
	pointed.value = column.edges[peek.index]
}
function closePeek() {
	Object.assign(peek, { key: "", index: -1 })
	pointed.value = null
}
function edgeUnder(column, event) {
	const box = event.currentTarget.getBoundingClientRect()
	return edgeAt(event.clientY, box.top, box.height, column.edges.length)
}
function onEdges(column, event) {
	if (event.pointerType !== "touch") peekAt(column, edgeUnder(column, event))
}
let onlyShown = false
function onEdgesDown(column, event) {
	const onSheet = peek.key === column.key && event.target.closest?.(".ophice-pile__peek")
	onlyShown = event.pointerType === "touch" && !onSheet
	// Also for the mouse: the piles may have opened under a pointer that has not moved since.
	if (!onSheet) peekAt(column, edgeUnder(column, event))
}
function onEdgesClick() {
	if (onlyShown) return (onlyShown = false)
	takePeeked()
}
function takePeeked() {
	const row = columns.value.find((column) => column.key === peek.key)?.edges[peek.index]
	if (row) take(row)
}
function peekTop(column) {
	const field = column.edges.length * heights.value.edge
	return Math.max(0, Math.min(Math.max(0, field - heights.value.sheet), peek.index * heights.value.edge - heights.value.sheet / 2))
}
const edgeLabel = (column) => (peek.key === column.key ? labelOf(column.edges[peek.index]) : __("{0} more ToDos", [column.edges.length]))
// Another box, other columns: what I pointed at is gone.
watch(columns, closePeek)

// --- Boxes

const boxes = computed(() => (props.open && pile.inside.length ? splitBox(pile.inside[pile.inside.length - 1]) : boxesFor(pile.total)))
async function pick(box) {
	if (splitBox(box)) {
		closeBox()
		pile.inside.push(box)
		return
	}
	if (pile.box?.start === box.start) return closeBox()
	try {
		await openBox(box)
	} catch (e) {
		notify.error(e?.messages?.[0] || e?.message || __("That did not work."))
	}
}

// --- When it is read: once for the closed pile, and each time I arrive. While I choose, nothing
// moves under my hands; what changes meanwhile is there the next time.

watch(
	() => props.open,
	(open) => {
		closeBoxes()
		if (open) loadPile()
	}
)
onMounted(() => {
	closeBoxes()
	if (props.open || !pile.loaded) loadPile()
})
useUserRealtime("cockpit_todos_changed", () => !props.open && loadPile(), { debounceMs: 2000 })
</script>

<style scoped>
.ophice-pile {
	display: flex;
	flex-direction: column;
	box-sizing: border-box;
	gap: 6px;
	line-height: var(--line);
	color: var(--ink-gray-8);
}
.ophice-pile__line {
	display: flex;
	flex-shrink: 0;
	align-items: center;
	gap: 6px;
	height: var(--line);
}
.ophice-pile__line > span {
	border-radius: 4px;
	background: var(--surface-white);
	padding: 0 6px;
}
.ophice-pile__line > span:empty {
	display: none;
}
.ophice-pile__back {
	flex-shrink: 0;
	border: 1px solid var(--outline-gray-3);
	border-radius: 4px;
	background: var(--surface-white);
	padding: 0 6px;
	line-height: calc(var(--line) - 2px);
}
.ophice-pile__back:hover {
	background: var(--surface-gray-2);
}
.ophice-pile__columns {
	display: grid;
	min-height: 0;
	flex: 1;
	grid-template-columns: repeat(4, minmax(0, 1fr));
	gap: 6px;
}
.ophice-pile:not(.ophice-pile--open) .ophice-pile__columns {
	align-items: end;
}
/* Over other places on the map: their names must not shine through the texts. */
.ophice-pile--spread {
	border: 1px dashed var(--outline-gray-3);
	border-radius: 8px;
	background: var(--surface-gray-1);
}
.ophice-pile__label {
	display: flex;
	gap: 4px;
	height: var(--line);
	border-radius: 4px;
	background: var(--surface-white);
	padding: 0 4px;
	color: var(--ink-gray-6);
}
.ophice-pile__sheet {
	display: block;
	width: 100%;
	height: var(--sheet);
	overflow: hidden;
	border: 1px solid var(--outline-gray-3);
	border-top-width: 0;
	background: var(--surface-white);
	padding: 0 5px;
	line-height: calc(var(--sheet) - 1px);
	text-align: left;
	text-overflow: ellipsis;
	white-space: nowrap;
}
.ophice-pile__label + .ophice-pile__sheet,
.ophice-pile__sheet:first-child {
	border-top-width: 1px;
	line-height: calc(var(--sheet) - 2px);
}
.ophice-pile__sheet:hover,
.ophice-pile__sheet:focus-visible {
	background: var(--surface-gray-2);
}
.ophice-pile__sheet--overdue {
	border-left: 3px solid var(--ink-red-3);
	padding-left: 3px;
}
.ophice-pile__sheet--taken,
.ophice-pile__sheet--taken:hover {
	background: var(--surface-blue-2);
	color: var(--ink-blue-3);
}
.ophice-pile__sheet--done {
	color: var(--ink-gray-4);
	text-decoration: line-through;
}
.ophice-pile__sheet--locked {
	cursor: default;
}
.ophice-pile__check {
	display: inline;
	width: 1em;
	height: 1em;
	margin-right: 3px;
	vertical-align: -0.125em;
}
.ophice-pile__edges {
	position: relative;
	display: block;
	width: 100%;
	cursor: pointer;
	border: 1px solid var(--outline-gray-3);
	border-top: 0;
	background: repeating-linear-gradient(to bottom, var(--surface-white) 0 calc(var(--edge) * 0.6), var(--outline-gray-3) calc(var(--edge) * 0.6) var(--edge));
}
.ophice-pile__peek {
	position: absolute;
	right: -3px;
	left: -3px;
	width: auto;
	border-top-width: 1px;
	border-color: var(--outline-gray-4);
	pointer-events: auto;
}
.ophice-pile__closed--empty .ophice-pile__lid {
	border-style: dashed;
	background: transparent;
}
.ophice-pile__closed--empty .ophice-pile__edges {
	display: none;
}
.ophice-pile__closed .ophice-pile__edges {
	cursor: default;
}
.ophice-pile__lid {
	display: block;
	height: var(--line);
	border: 1px solid var(--outline-gray-3);
	border-radius: 3px 3px 0 0;
	background: var(--surface-white);
	text-align: center;
	line-height: calc(var(--line) - 2px);
}
.ophice-pile__boxes {
	display: flex;
	flex-shrink: 0;
	flex-wrap: wrap;
	align-items: flex-end;
	column-gap: 6px;
	row-gap: 6px;
	padding-top: 6px;
}
.ophice-pile__box {
	position: relative;
	display: flex;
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
button.ophice-pile__box:hover {
	filter: brightness(1.08);
}
/* A colour for each size, darker the more is in it. Not blue (taken) and not red (overdue). */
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
.ophice-pile__box--open {
	outline: 2px solid var(--ink-blue-3);
	outline-offset: 2px;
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
