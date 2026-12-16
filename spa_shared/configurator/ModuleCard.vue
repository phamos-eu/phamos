<template>
	<!-- A module or app in stages B and C (#2246). Catalog texts are shown as text, never as HTML.
	     The slider is the choice (#2381): 0 is not chosen, 1–10 the customer's felt depth. It is always there, so a
	     card keeps its size (#2375); choosing only changes border and background. A click on the card sets 5, or 0
	     when it is chosen. Details open in a dialog; dependency hints sit in a strip under the grid. -->
	<li
		class="flex h-full flex-col gap-2 rounded-lg border p-4"
		:class="chosen ? 'border-outline-gray-5 bg-surface-gray-2' : 'border-outline-gray-2 bg-surface-white'"
	>
		<button type="button" class="flex w-full flex-1 items-start text-left" :aria-pressed="chosen" @click="$emit('toggle')">
			<span class="min-w-0 flex-1">
				<span class="flex items-baseline justify-between gap-2">
					<span class="text-base font-semibold text-ink-gray-9">{{ module.title }}</span>
					<kbd v-if="shortcut" class="hidden shrink-0 rounded border border-outline-gray-2 px-1 text-xs text-ink-gray-5 sm:inline">
						{{ shortcut }}
					</kbd>
				</span>
				<span v-if="module.short_description" class="mt-1 block text-sm text-ink-gray-6">{{ module.short_description }}</span>
			</span>
		</button>

		<div class="flex flex-col gap-0.5">
			<label :for="sliderId" class="flex items-baseline justify-between text-sm text-ink-gray-7">
				<span>{{ __("Felt depth") }}</span>
				<span class="font-medium tabular-nums text-ink-gray-9">{{ depth }}</span>
			</label>
			<input
				:id="sliderId"
				type="range"
				min="0"
				max="10"
				step="1"
				class="w-full accent-[var(--surface-gray-7,#383838)]"
				:value="depth"
				:aria-valuetext="depthText"
				@input="$emit('depth', Number($event.target.value))"
			/>
			<span class="flex justify-between text-xs text-ink-gray-5" aria-hidden="true">
				<span>{{ __("0 Not needed") }}</span>
				<span>{{ __("10 Deeply in all processes") }}</span>
			</span>
		</div>

		<div v-if="module.popularity || hasMore" class="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm text-ink-gray-5">
			<span v-if="module.popularity">
				{{ module.popularity }}<template v-if="module.popularity_count != null"> ({{ module.popularity_count }})</template>
			</span>
			<button v-if="hasMore" type="button" class="text-ink-gray-6 underline" aria-haspopup="dialog" @click="openMore">
				{{ __("More") }}
			</button>
		</div>

		<!-- Native dialog: Esc and the backdrop close it, focus returns to "More". -->
		<dialog
			v-if="hasMore"
			ref="moreDialog"
			class="w-[min(32rem,calc(100vw-2rem))] rounded-lg border border-outline-gray-2 bg-surface-white p-0 text-ink-gray-8 backdrop:bg-black/30"
			:aria-labelledby="moreId"
			@click.self="closeMore"
		>
			<div class="flex flex-col gap-3 p-5 text-sm">
				<h2 :id="moreId" class="text-lg font-semibold text-ink-gray-9">{{ module.title }}</h2>
				<p v-if="extraSummary">{{ extraSummary }}</p>
				<p v-if="page.complexity || page.duration" class="text-ink-gray-6">
					<template v-if="page.complexity">{{ __("Complexity: {0}", [page.complexity]) }}</template>
					<template v-if="page.complexity && page.duration"> · </template>
					<template v-if="page.duration">{{ __("Typical duration: {0}", [page.duration]) }}</template>
				</p>
				<div v-if="dependencies.length">
					<p class="font-medium text-ink-gray-8">{{ __("Works best together with") }}</p>
					<ul class="mt-1 flex flex-col gap-1">
						<li v-for="dep in dependencies" :key="dep.module">
							<span class="text-ink-gray-8">{{ dep.title }}</span>
							<span class="text-ink-gray-5"> ({{ dep.strength_label }})</span>
							<template v-if="dep.reason">: {{ dep.reason }}</template>
						</li>
					</ul>
				</div>
				<p v-if="module.publisher" class="text-ink-gray-6">{{ __("Publisher: {0}", [module.publisher]) }}</p>
				<div class="flex flex-wrap items-center gap-x-4 gap-y-2">
					<a v-if="page.url" :href="page.url" target="_blank" rel="noopener" class="text-ink-gray-7 underline">
						{{ __("Open the module page") }}
					</a>
					<a v-if="safeRepository" :href="safeRepository" target="_blank" rel="noopener noreferrer" class="text-ink-gray-7 underline">
						{{ __("Source code") }}
					</a>
					<div class="flex-1" />
					<Button size="sm" @click="closeMore">{{ __("Close") }}</Button>
				</div>
			</div>
		</dialog>
	</li>
</template>

<script setup>
import Button from "frappe-ui/src/components/Button/Button.vue"
import { computed, ref } from "vue"
import { __ } from "../utils/i18n.js"

const props = defineProps({
	module: { type: Object, required: true },
	chosen: { type: Boolean, default: false },
	// the felt depth, 0–10 (#2381); 0 when not chosen
	depth: { type: Number, default: 0 },
	// titles of all catalog entries by name, for "Works best together with"
	titles: { type: Object, default: () => ({}) },
	shortcut: { type: [Number, String], default: null },
})
defineEmits(["toggle", "depth"])

const moreDialog = ref(null)
const sliderId = computed(() => `module-depth-${String(props.module.name).replace(/[^A-Za-z0-9_-]/g, "-")}`)
const depthText = computed(() => (props.depth ? __("{0} of 10", [props.depth]) : __("Not needed")))
const moreId = computed(() => `module-more-${String(props.module.name).replace(/[^A-Za-z0-9_-]/g, "-")}`)

function openMore() {
	moreDialog.value?.showModal?.()
}

function closeMore() {
	moreDialog.value?.close?.()
}

// the published module page's summary, complexity, typical duration and URL (web.get_catalog)
const page = computed(() => props.module.page || {})
const dependencies = computed(() =>
	(props.module.dependencies || []).map((dep) => ({ ...dep, title: props.titles[dep.module] || dep.module }))
)
// Only http(s) links from the catalog are shown.
const safeRepository = computed(() => (/^https?:\/\//i.test(props.module.repository_url || "") ? props.module.repository_url : ""))
// the module page's summary, unless it only repeats the card's own description
const extraSummary = computed(() =>
	page.value.summary && page.value.summary !== props.module.short_description ? page.value.summary : ""
)
const hasMore = computed(() =>
	Boolean(
		extraSummary.value ||
			page.value.url ||
			page.value.complexity ||
			page.value.duration ||
			dependencies.value.length ||
			props.module.publisher ||
			safeRepository.value
	)
)
</script>
