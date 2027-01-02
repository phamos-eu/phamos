<template>
	<!-- Estimating a past project (#2571). Nothing here says which project it is. -->
	<div class="h-full min-h-0 overflow-y-auto bg-surface-gray-1 p-3 sm:p-5">
		<div class="flex flex-col gap-5">
			<p v-if="estimates.error" class="rounded-lg border border-outline-gray-2 bg-surface-red-1 p-4 text-sm text-ink-red-4" role="alert">{{ estimates.error }}</p>
			<p v-else-if="!estimates.loaded" class="text-sm text-ink-gray-5">{{ __("Loading…") }}</p>
			<p v-else-if="!hasEstimates()" class="text-sm text-ink-gray-6">{{ __("There is nothing to estimate for you.") }}</p>
			<template v-else>
				<!-- right after saving -->
				<section v-if="saved" ref="savedBox" tabindex="-1" class="rounded-lg border border-outline-gray-2 bg-surface-white p-5 outline-none" aria-live="polite">
					<h2 class="text-base font-semibold text-ink-gray-9">{{ __("Your estimate is saved. This is how it went:") }}</h2>
					<dl class="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
						<div>
							<dt class="text-sm text-ink-gray-5">{{ __("Your estimate") }}</dt>
							<dd class="mt-1 text-2xl font-semibold tabular-nums text-ink-gray-9">{{ range(saved) }}</dd>
						</div>
						<div>
							<dt class="text-sm text-ink-gray-5">{{ __("Really booked") }}</dt>
							<dd class="mt-1 text-2xl font-semibold tabular-nums text-ink-gray-9">{{ real(saved) }}</dd>
						</div>
					</dl>
					<p class="mt-3 text-sm text-ink-gray-7">{{ verdict(saved) }}</p>
				</section>

				<section v-if="round && round.worked_on_it" class="rounded-lg border border-outline-gray-2 bg-surface-white p-5">
					<h2 class="text-base font-semibold text-ink-gray-9">{{ __("You can't take part in this round") }}</h2>
					<p class="mt-2 text-sm text-ink-gray-7">{{ __("You booked time on this project, so you know the answer. The next project comes after {0}.", [day(round.closes_on)]) }}</p>
				</section>

				<section v-else-if="round" class="rounded-lg border border-outline-gray-2 bg-surface-white p-5">
					<div class="flex flex-wrap items-baseline justify-between gap-2">
						<h2 class="text-base font-semibold text-ink-gray-9">{{ __("How many hours did this project take?") }}</h2>
						<span class="text-sm text-ink-gray-5">{{ __("Open until {0}", [day(round.closes_on)]) }}</span>
					</div>
					<p class="mt-2 text-sm text-ink-gray-7">
						{{ __("Enter all hours booked from the start until go-live, optimistic and conservative. Leave a line empty if you can't say. You can't change your estimate after saving.") }}
					</p>
					<p v-if="namesShown" class="mt-2 text-sm font-semibold text-ink-gray-9">{{ __("The Implementation team can see your estimate with your name.") }}</p>
					<p class="mt-2 text-sm text-ink-gray-5">{{ round.size ? __("Users of the system: {0}", [round.size]) : __("Number of users not known") }}</p>

					<form class="mt-4" @submit.prevent="save" @keydown.enter="onEnter">
						<!-- on a phone the two numbers stand below the name of the line -->
						<table class="block w-full text-base sm:table">
							<thead class="block sm:table-header-group">
								<tr class="grid grid-cols-2 text-sm text-ink-gray-5 sm:table-row">
									<th scope="col" class="hidden py-1 pr-3 text-left font-normal sm:table-cell">{{ __("Part of the Work") }}</th>
									<th scope="col" class="py-1 pr-2 text-right font-normal sm:w-36">{{ __("Optimistic") }}</th>
									<th scope="col" class="py-1 text-right font-normal sm:w-36">{{ __("Conservative") }}</th>
								</tr>
							</thead>
							<tbody class="block sm:table-row-group">
								<tr v-for="(line, index) in round.lines" :key="index" class="grid grid-cols-2 border-t border-outline-gray-2 align-top sm:table-row">
									<th scope="row" class="col-span-2 pt-2 sm:table-cell sm:pb-2 pr-3 text-left font-medium text-ink-gray-8">
										{{ line.title }}
										<span v-if="line.detail" class="block text-sm font-normal text-ink-gray-5">{{ line.detail }}</span>
										<span v-if="problem(index)" class="block text-sm font-normal text-ink-red-4">{{ problem(index) }}</span>
									</th>
									<td v-for="key in ['from', 'to']" :key="key" class="py-2 pl-2 text-right">
										<input
											v-model="typed[index][key]"
											type="number"
											min="0"
											step="any"
											inputmode="decimal"
											class="form-input w-full rounded border-outline-gray-2 bg-surface-white text-right text-base tabular-nums text-ink-gray-9"
											:aria-label="`${line.title}: ${key === 'from' ? __('Optimistic') : __('Conservative')}`"
											:aria-invalid="Boolean(problem(index))"
										/>
									</td>
								</tr>
							</tbody>
							<tfoot class="block sm:table-footer-group">
								<tr class="grid grid-cols-2 border-t border-outline-gray-3 font-semibold text-ink-gray-9 sm:table-row">
									<th scope="row" class="col-span-2 pt-2 sm:table-cell sm:pb-2 pr-3 text-left">{{ __("Total") }}</th>
									<td class="py-2 pr-3 text-right tabular-nums">{{ formatNumber(sum.from) }}</td>
									<td class="py-2 pr-3 text-right tabular-nums">{{ formatNumber(sum.to) }}</td>
								</tr>
							</tfoot>
						</table>
						<p v-if="sum.skipped && sum.skipped < typed.length" class="mt-2 text-sm text-ink-gray-5">
							{{ __("With an empty line, your total can't be compared with the real hours.") }}
						</p>
						<p v-if="saveError" class="mt-2 text-sm text-ink-red-4" role="alert">{{ saveError }}</p>
						<div class="mt-4 flex items-center justify-end gap-3">
							<span class="hidden text-sm text-ink-gray-5 sm:inline">{{ __("Ctrl or Cmd + Enter saves") }}</span>
							<Button type="submit" variant="solid" :loading="saving" :disabled="!canSave">{{ __("Save Estimate") }}</Button>
						</div>
					</form>
				</section>

				<p v-else-if="!saved" class="rounded-lg border border-outline-gray-2 bg-surface-white p-5 text-sm text-ink-gray-7">
					{{ __("No project is waiting for your estimate. You get a notification when the next one starts.") }}
				</p>

				<section v-if="results.length">
					<h2 class="text-sm font-semibold text-ink-gray-9">{{ __("My results") }}</h2>
					<p class="mb-2 mt-1 text-sm text-ink-gray-5">{{ namesShown ? __("The list of your results is only for you.") : __("Only you see this.") }}</p>
					<ul class="divide-y divide-outline-gray-1 rounded-lg border border-outline-gray-2 bg-surface-white">
						<li v-for="row in results" :key="row.round" class="grid gap-x-4 gap-y-1 px-4 py-3 text-sm sm:grid-cols-[minmax(0,1fr)_auto_auto] sm:items-baseline">
							<span class="min-w-0">
								<span class="block truncate text-ink-gray-9" :title="row.modules.join(', ')">{{ row.modules.join(", ") || __("Without modules") }}</span>
								<span class="text-ink-gray-5">{{ formatDate(row.estimated_on) }} · {{ verdict(row) }}</span>
							</span>
							<span class="tabular-nums text-ink-gray-7">{{ __("Estimated: {0}", [range(row)]) }}</span>
							<span class="font-medium tabular-nums text-ink-gray-9">{{ __("Real: {0}", [real(row)]) }}</span>
						</li>
					</ul>
				</section>
			</template>
		</div>
	</div>
</template>

<script setup>
import { Button } from "frappe-ui"
import { computed, nextTick, onMounted, ref, watch } from "vue"
import { formatNumber } from "@spa/contracts/contractFormat.js"
import { errorMessage } from "@spa/utils/autosaveCore.js"
import { formatDate } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import { comparison, lineProblem, totals } from "../estimateHours.js"
import { estimates, hasEstimates, loadEstimates, saveEstimate } from "../estimatesStore.js"

const round = computed(() => estimates.data?.round || null)
const results = computed(() => estimates.data?.results || [])
const namesShown = computed(() => Boolean(estimates.data?.names_shown))

// one {from, to} per line of the round; a reload of the same round keeps what was typed
const typed = ref([])
watch(
	() => round.value?.round,
	() => (typed.value = (round.value?.lines || []).map(() => ({ from: "", to: "" }))),
	{ immediate: true }
)
const sum = computed(() => totals(typed.value))
const canSave = computed(() => sum.value.skipped < typed.value.length && !typed.value.some((line) => lineProblem(line)))

/** Shown once the line has both numbers, or after trying to save. */
const tried = ref(false)
function problem(index) {
	const found = typed.value[index] && lineProblem(typed.value[index])
	if (found === "order") return __("Conservative must not be below optimistic.")
	return found === "half" && tried.value ? __("Enter both numbers, or leave both empty.") : ""
}

const saving = ref(false)
const saveError = ref("")
const saved = ref(null)
const savedBox = ref(null)

function onEnter(event) {
	if (event.target.tagName !== "INPUT") return
	// Enter alone would save a half-filled page that can't be changed afterwards.
	event.preventDefault()
	if (event.ctrlKey || event.metaKey) save()
}

async function save() {
	tried.value = true
	if (saving.value || !canSave.value) return
	saving.value = true
	saveError.value = ""
	const hours = (value) => (value === "" ? null : Number(value))
	try {
		saved.value = await saveEstimate(
			round.value.round,
			round.value.lines.map(({ line_type, module }, index) => ({
				line_type,
				module,
				hours_from: hours(typed.value[index].from),
				hours_to: hours(typed.value[index].to),
			})),
			namesShown.value
		)
		tried.value = false
		await loadEstimates()
		await nextTick()
		savedBox.value?.focus()
	} catch (e) {
		saveError.value = errorMessage(e, __("Your estimate could not be saved."))
	} finally {
		saving.value = false
	}
}

/** The day of a server time, without the clock. */
const day = (value) => formatDate(String(value).slice(0, 10))
const range = (row) => __("{0} to {1} h", [formatNumber(row.hours_from), formatNumber(row.hours_to)])
const real = (row) => (row.real_hours == null ? __("not known") : __("{0} h", [formatNumber(row.real_hours)]))

function verdict(row) {
	if (row.real_hours == null) return __("The project is no longer there.")
	return {
		inside: __("The real hours are within your range."),
		below: __("It took less than you thought."),
		above: __("It took more than you thought."),
		"": __("Not compared, because you left a line empty."),
	}[comparison(row)]
}

onMounted(loadEstimates)
</script>
