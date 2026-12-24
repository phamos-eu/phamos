<template>
	<!-- The follow-up band (#1793): how the prospect answers the configurator's follow-up questions.
	     The prospect's ranking first, then one chip per mail in the order they chose. The mails and
	     replies themselves stay in the Conversation panel; ToDo, stage and closing date are ERPNext's. -->
	<div class="space-y-3 text-sm">
		<p v-if="loading && !data" class="text-ink-gray-5">{{ __("Loading…") }}</p>
		<p v-else-if="!data" class="text-ink-gray-5">{{ __("No configurator request") }}</p>
		<template v-else>
			<div v-if="data.ranking">
				<div class="text-xs text-ink-gray-5">{{ __("Ranking") }}</div>
				<div class="font-medium text-ink-gray-9">{{ data.ranking }}</div>
			</div>

			<div class="flex flex-wrap gap-x-3 gap-y-1 text-xs text-ink-gray-6">
				<span v-if="data.qualification_status">{{ __(data.qualification_status) }}</span>
				<a v-if="data.opportunity" :href="`/app/opportunity/${data.opportunity}`" class="hover:text-ink-gray-9 hover:underline">
					{{ data.sales_stage ? __(data.sales_stage) : __("Opportunity") }}
				</a>
				<span v-if="data.expected_closing">{{ __("Closing {0}", [formatDate(data.expected_closing)]) }}</span>
			</div>

			<p v-if="data.paused" class="rounded bg-surface-amber-1 px-2 py-1 text-xs text-ink-amber-3">
				{{ __("Paused: nothing is sent until you resume.") }}
			</p>

			<p v-if="!data.rows.length" class="text-ink-gray-5">{{ __("No follow-up questions yet") }}</p>
			<div class="space-y-1.5">
				<button
					v-for="row in data.rows"
					:key="row.name"
					type="button"
					class="flex w-full items-center gap-2 rounded-md border border-outline-gray-2 px-2.5 py-1.5 text-left hover:bg-surface-gray-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
					:title="row.status === 'Completed' ? __('Show answers') : __('Open in Desk')"
					@click="open(row)"
				>
					<span class="min-w-0 flex-1 truncate text-ink-gray-8">
						{{ row.set_title }}<span v-if="row.part_count > 1" class="text-ink-gray-5"> {{ row.part }}/{{ row.part_count }}</span>
					</span>
					<FeatherIcon
						v-if="row.ai_used === 'Partly' || row.ai_used === 'Mostly'"
						name="cpu"
						class="h-3.5 w-3.5 flex-none text-ink-gray-5"
						:title="__('AI assistant: {0}', [__(row.ai_used)])"
					/>
					<FeatherIcon
						v-if="row.open_todo"
						name="alert-circle"
						class="h-3.5 w-3.5 flex-none text-ink-amber-3"
						:title="__('Open ToDo')"
					/>
					<span v-if="row.response_hours" class="flex-none tabular-nums text-xs text-ink-gray-5">{{ row.response_hours }} h</span>
					<Badge :label="__(row.status)" :theme="theme(row.status)" size="sm" variant="subtle" />
				</button>
			</div>

			<div class="flex flex-wrap gap-2">
				<Button size="sm" icon-left="file-text" :label="__('Digest')" @click="showDigest()" />
				<Button
					v-if="data.can_write"
					size="sm"
					:icon-left="data.paused ? 'play' : 'pause'"
					:label="data.paused ? __('Resume chain') : __('Pause chain')"
					:loading="saving"
					@click="togglePause"
				/>
			</div>
		</template>

		<Dialog v-model="dialogOpen" :options="{ title: dialogTitle, size: '2xl' }">
			<template #body-content>
				<div class="followup-digest max-h-[70vh] overflow-y-auto text-sm text-ink-gray-8" v-html="dialogHtml" />
			</template>
		</Dialog>
	</div>
</template>

<script setup>
import { computed, ref, watch } from "vue"
import { Badge, Button, Dialog, FeatherIcon, call, toast } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { formatDate } from "@spa/utils/datetime"

const props = defineProps({
	lead: { type: String, required: true },
	embedded: { type: Boolean, default: false },
})
const emit = defineEmits(["state"])

const API = "phamos.configurator.api"
const data = ref(null)
const loading = ref(false)
const saving = ref(false)
const dialogOpen = ref(false)
const dialogTitle = ref("")
const dialogHtml = ref("")

const THEMES = { Completed: "green", Sent: "blue", Opened: "blue", Started: "blue", Paused: "orange", Expired: "red", "Opted out": "red" }
const theme = (status) => THEMES[status] || "gray"

async function load() {
	loading.value = true
	try {
		data.value = await call(`${API}.list_followups_for_lead`, { lead: props.lead })
	} catch (e) {
		data.value = null
	} finally {
		loading.value = false
	}
}

// The digest is built on the server; every value in it is escaped there.
async function showDigest(row) {
	dialogTitle.value = row ? row.set_title : __("Follow-up digest")
	dialogHtml.value = await call(`${API}.get_digest`, row ? { followup: row.name } : { configuration: data.value.configuration })
	dialogOpen.value = true
}

function open(row) {
	if (row.status === "Completed") showDigest(row)
	else window.open(`/app/configurator-follow-up/${row.name}`, "_blank")
}

async function togglePause() {
	saving.value = true
	try {
		await call(`${API}.set_chain_paused`, { configuration: data.value.configuration, paused: data.value.paused ? 0 : 1 })
		await load()
	} catch (e) {
		toast.error(e?.messages?.[0] || __("Could not save"))
	} finally {
		saving.value = false
	}
}

// The rail: "2 of 5 answered", and open ToDos as the badge.
const answered = computed(() => (data.value?.rows || []).filter((r) => !r.kickoff && r.status === "Completed").length)
const total = computed(() => (data.value?.rows || []).filter((r) => !r.kickoff).length)
watch(
	[data, answered, total],
	() => {
		const todos = (data.value?.rows || []).filter((r) => r.open_todo).length
		const summary = data.value ? __("{0} of {1} answered", [answered.value, total.value]) : __("No configurator request")
		emit("state", { summary, badge: todos ? String(todos) : "" })
	},
	{ immediate: true }
)

watch(() => props.lead, load, { immediate: true })
</script>

<style scoped>
.followup-digest :deep(h3) {
	font-weight: 600;
	font-size: 1rem;
	margin-bottom: 0.5rem;
}
.followup-digest :deep(h4) {
	font-weight: 600;
	margin-top: 1rem;
}
.followup-digest :deep(ul) {
	list-style: disc;
	padding-left: 1.25rem;
}
.followup-digest :deep(p) {
	margin: 0.25rem 0;
}
</style>
