<template>
	<!-- What new dates for a chapter do to the plan (#2219 decision 11): how the end date moves and
	     which dependencies would overlap, from preview_chapter_dates. Shown in the propose dialog
	     and under an open date proposal in the chapter panel; it informs, it never blocks. -->
	<div v-if="effect || (showError && error)" aria-live="polite">
		<p v-if="!effect" class="text-ink-red-4">{{ error }}</p>
		<template v-else>
			<p :class="effect.end_shift_days > 0 ? 'text-ink-amber-3' : 'text-ink-gray-7'">
				{{ effect.end_shift_days ? __("End date {0}", [shiftLabel(effect.end_shift_days, __)]) : __("End date unchanged") }}
			</p>
			<p v-for="clash in effect.clashes" :key="clash.chapter" class="text-ink-red-4">
				{{ clash.direction === "depends on" ? __("Overlaps {0}, which it waits for", [clash.title]) : __("Overlaps {0}, which waits for it", [clash.title]) }}
			</p>
		</template>
	</div>
</template>

<script setup>
import { onBeforeUnmount, ref, watch } from "vue"
import { call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import spaConfig from "../config"
import { shiftLabel } from "../utils/decisions.js"

const props = defineProps({
	implementation: { type: String, required: true },
	chapter: { type: String, required: true },
	/** the dates to try; "" or null keeps the chapter's own */
	start: { type: String, default: null },
	end: { type: String, default: null },
	/** ms to wait after the dates stop changing (while someone types them) */
	delay: { type: Number, default: 0 },
	/** show why the check failed; off where the effect is only extra information */
	showError: { type: Boolean, default: false },
})

const effect = ref(null)
const error = ref("")
let timer = null
let requestId = 0

watch(
	() => [props.chapter, props.start, props.end],
	() => {
		clearTimeout(timer)
		requestId++ // an answer still on its way is for other dates now
		effect.value = null
		error.value = ""
		if (!props.start && !props.end) return
		timer = setTimeout(load, props.delay)
	},
	{ immediate: true }
)
onBeforeUnmount(() => clearTimeout(timer))

async function load() {
	const id = ++requestId
	try {
		const result = await call(`${spaConfig.api}.preview_chapter_dates`, {
			implementation: props.implementation,
			chapter: props.chapter,
			planned_start: props.start || null,
			target_date: props.end || null,
		})
		if (id === requestId) effect.value = result
	} catch (e) {
		if (id === requestId) error.value = e?.messages?.[0] || e?.message || __("Could not check the new dates")
	}
}
</script>
