<template>
	<!-- Hosting and support on one screen (#2378): one table per block, a radio per row, nothing selected.
	     The last row "Not decided yet" stores "" and counts as "I don't know". Native radio groups: arrow keys
	     move within a table, Tab goes to the next one; 1–9 choose in the table that has the focus. -->
	<div class="flex flex-col gap-6">
		<section v-for="(block, b) in blocks" :key="block.key" class="flex flex-col gap-2">
			<h2 :id="`operation-${block.key}`" class="text-base font-semibold text-ink-gray-8">{{ block.title }}</h2>
			<p class="text-sm text-ink-gray-6">{{ block.intro }}</p>
			<!-- the group role sits on a wrapper: on the <table> it would hide the rows and headers from screen readers -->
			<div role="radiogroup" :aria-labelledby="`operation-${block.key}`">
			<table class="w-full border-separate border-spacing-0 overflow-hidden rounded-lg border border-outline-gray-2 bg-surface-white text-left">
				<thead class="hidden sm:table-header-group">
					<tr class="text-xs text-ink-gray-5">
						<th scope="col" class="w-10 border-b border-outline-gray-2 px-3 py-2 font-normal"><span class="sr-only">{{ __("Choice") }}</span></th>
						<th scope="col" class="border-b border-outline-gray-2 px-3 py-2 font-normal">{{ __("Option") }}</th>
						<th scope="col" class="hidden border-b border-outline-gray-2 px-3 py-2 font-normal sm:table-cell">{{ __("What it means") }}</th>
					</tr>
				</thead>
				<tbody>
					<tr
						v-for="(row, r) in rowsOf(block)"
						:key="row.value"
						class="cursor-pointer align-top"
						:class="isChosen(block, row) ? 'bg-surface-gray-2' : 'hover:bg-surface-gray-1'"
						@click="choose(b, r)"
					>
						<td class="w-10 px-3 py-2.5" :class="cellBorder(block, r)">
							<input
								:id="`operation-${block.key}-${r}`"
								:ref="(el) => (inputs[`${b}:${r}`] = el)"
								type="radio"
								class="form-radio mt-0.5"
								:name="`operation-${block.key}`"
								:checked="isChosen(block, row)"
								@focus="focusedBlock = b"
								@click.stop
								@change="choose(b, r)"
							/>
						</td>
						<td class="px-3 py-2.5" :class="cellBorder(block, r)">
							<label :for="`operation-${block.key}-${r}`" class="flex cursor-pointer items-baseline justify-between gap-2" @click.stop>
								<span class="text-base font-medium text-ink-gray-9">{{ row.label }}</span>
								<kbd v-if="r < 9" class="hidden shrink-0 rounded border border-outline-gray-2 px-1 text-xs text-ink-gray-5 sm:inline">{{ r + 1 }}</kbd>
							</label>
							<!-- on a phone the description sits under the name -->
							<template v-if="row.help">
								<p ref="clamped" :data-row="`${block.key}-${row.value}`" class="mt-1 text-sm text-ink-gray-6 sm:hidden" :class="open === row.value ? '' : 'line-clamp-2'">{{ row.help }}</p>
								<button v-if="isLong(block, row)" type="button" class="text-sm text-ink-gray-5 underline sm:hidden" :aria-expanded="open === row.value" @click.stop="open = open === row.value ? '' : row.value">
									{{ open === row.value ? __("Less") : __("More") }}
								</button>
							</template>
						</td>
						<td class="hidden px-3 py-2.5 text-sm text-ink-gray-6 sm:table-cell" :class="cellBorder(block, r)">
							<p ref="clamped" :data-row="`${block.key}-${row.value}`" :class="open === row.value ? '' : 'line-clamp-2'">{{ row.help }}</p>
							<button v-if="isLong(block, row)" type="button" class="text-ink-gray-5 underline" :aria-expanded="open === row.value" @click.stop="open = open === row.value ? '' : row.value">
								{{ open === row.value ? __("Less") : __("More") }}
							</button>
						</td>
					</tr>
				</tbody>
			</table>
			</div>
		</section>
	</div>
</template>

<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { __ } from "../utils/i18n.js"

const props = defineProps({
	// [{key, field, title, intro, items: [{name, item_name, description}]}], blocks without items left out
	blocks: { type: Array, default: () => [] },
	// the answers: answers[block.field] is the chosen Item, answers.answers.unknown the "Not decided yet" keys
	answers: { type: Object, required: true },
})
const emit = defineEmits(["choose"])

const UNDECIDED = "__undecided__"
const focusedBlock = ref(0)
const open = ref("")
const inputs = {}

function rowsOf(block) {
	return [
		...block.items.map((item) => ({ value: item.name, label: item.item_name || item.name, help: item.description || "" })),
		{ value: UNDECIDED, label: __("Not decided yet"), help: __("We advise you on it") },
	]
}

function isChosen(block, row) {
	if (row.value === UNDECIDED) return !props.answers[block.field] && props.answers.answers.unknown.includes(block.key)
	return props.answers[block.field] === row.value
}

function cellBorder(block, r) {
	return r < block.items.length ? "border-b border-outline-gray-2" : ""
}

// Which descriptions don't fit in two lines, measured on the clamped text (its width depends on the screen),
// so "More" shows exactly when something is cut off. Measured after render and on resize.
const clamped = ref([])
const overflowing = ref(new Set())

function measure() {
	const cut = new Set(overflowing.value)
	for (const el of clamped.value) {
		// an opened description isn't clamped: keep what it measured while it was
		if (!el.classList.contains("line-clamp-2") || !el.offsetParent) continue
		if (el.scrollHeight > el.clientHeight + 1) cut.add(el.dataset.row)
		else cut.delete(el.dataset.row)
	}
	overflowing.value = cut
}

onMounted(() => {
	nextTick(measure)
	window.addEventListener("resize", measure)
})
onBeforeUnmount(() => window.removeEventListener("resize", measure))
// other Items (a language switch, a resumed configuration) mean other texts to measure
watch(() => props.blocks, () => nextTick(measure), { deep: true })

/** Whether the description of `row` is cut at two lines: then "More" shows the rest in the row. */
function isLong(block, row) {
	return overflowing.value.has(`${block.key}-${row.value}`)
}

/** Row `r` of block `b`; emits (block, value, undecided). */
function choose(b, r) {
	const block = props.blocks[b]
	const row = block && rowsOf(block)[r]
	if (!row) return
	focusedBlock.value = b
	emit("choose", block, row.value === UNDECIDED ? "" : row.value, row.value === UNDECIDED)
	inputs[`${b}:${r}`]?.focus?.()
}

/** 1–9 from the page's keyboard handler: that row in the table with the focus (the first at the start). */
function chooseIndex(index) {
	choose(focusedBlock.value, index)
}

defineExpose({ choose: chooseIndex })
</script>
