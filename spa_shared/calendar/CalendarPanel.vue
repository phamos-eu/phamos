<template>
	<!-- The details of one appointment, beside the week (#2479). -->
	<aside class="overflow-y-auto border-outline-gray-2 bg-surface-white p-4" :aria-label="__('Appointment details')">
		<div class="flex items-start justify-between gap-2">
			<h2 class="min-w-0 break-words text-base font-semibold" :class="entry.cancelled ? 'line-through' : ''">
				{{ entryTitle(entry) }}
			</h2>
			<Button variant="ghost" icon="x" :label="__('Close (Esc)')" :title="__('Close (Esc)')" @click="emit('close')" />
		</div>
		<p v-if="item.person" class="text-sm text-ink-gray-7">{{ item.person }}</p>
		<p class="mt-1 text-sm tabular-nums text-ink-gray-7">{{ whenText(item) }}</p>
		<div v-if="flags.length" class="mt-2 flex flex-wrap gap-1.5">
			<Badge v-for="flag in flags" :key="flag" :label="flag" size="sm" variant="subtle" />
		</div>
		<p v-if="why" class="mt-3 text-sm text-ink-gray-6">{{ why }}</p>
		<dl v-if="entry.location || entry.description" class="mt-4 space-y-3 text-sm">
			<div v-if="entry.location">
				<dt class="text-xs text-ink-gray-5">{{ __("Place") }}</dt>
				<dd class="break-words"><LinkedText :text="entry.location" /></dd>
			</div>
			<div v-if="entry.description">
				<dt class="text-xs text-ink-gray-5">{{ __("Details") }}</dt>
				<dd class="whitespace-pre-line break-words"><LinkedText :text="entry.description" /></dd>
			</div>
		</dl>
		<div class="mt-4 flex flex-wrap gap-2">
			<Button v-if="entry.record" :link="deskRecordUrl(entry.record.doctype, entry.record.name)">
				<template #prefix><FeatherIcon name="external-link" class="h-4 w-4" /></template>
				{{ __("Open {0}", [__(entry.record.doctype)]) }}
			</Button>
			<Button v-if="entry.in_mailcow && sogoUrl" :link="sogoDayUrl(sogoUrl, item.start)">
				<template #prefix><FeatherIcon name="external-link" class="h-4 w-4" /></template>
				{{ __("Open in SOGo") }}
			</Button>
		</div>
	</aside>
</template>

<script setup>
import { computed } from "vue"
import { Badge, Button, FeatherIcon } from "frappe-ui"
import { deskRecordUrl } from "@spa/utils/deskUrl.js"
import { __ } from "@spa/utils/i18n.js"
import LinkedText from "./LinkedText.vue"
import { entryFlags, entryTitle, readOnlyText, sogoDayUrl, whenText } from "./text.js"

const props = defineProps({
	item: { type: Object, required: true },
	sogoUrl: { type: String, default: "" },
	/** my own appointments can be changed here, so say why this one can't */
	explain: { type: Boolean, default: false },
})
const emit = defineEmits(["close"])

const entry = computed(() => props.item.entry)
const why = computed(() => (props.explain ? readOnlyText(entry.value) : ""))
const flags = computed(() => entryFlags(entry.value))
</script>
