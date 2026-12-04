<template>
	<!-- Decisions (#2242): every change to the agreed plan of this implementation (#1971), what
	     waits for the viewer's side on top. Staff and customers see the same list (#2219 decision 8);
	     the buttons come from the server (get_changes, `actions`), which checks each decision again. -->
	<div class="flex h-full min-h-0 flex-col gap-2 bg-surface-gray-1 p-4">
		<header class="flex flex-wrap items-center gap-x-4 gap-y-2">
			<h1 class="text-lg font-semibold text-ink-gray-9">{{ __("Decisions") }}</h1>
			<MethodNote class="min-w-[12rem] flex-1" :summary="note.summary" :details="note.details" />
		</header>

		<div v-if="error" class="flex items-center gap-2 rounded-lg border border-outline-gray-2 bg-surface-red-1 px-3 py-2 text-sm text-ink-red-4" role="alert">
			<span class="flex-1">{{ error }}</span>
			<button type="button" class="rounded p-0.5 hover:bg-surface-red-2" :aria-label="__('Close')" @click="error = ''">
				<FeatherIcon name="x" class="h-4 w-4" />
			</button>
		</div>

		<div class="min-h-0 flex-1 overflow-y-auto">
			<div class="mx-auto flex max-w-4xl flex-col gap-4 pb-4">
				<p v-if="loading && !data" class="text-sm text-ink-gray-5">{{ __("Loading…") }}</p>
				<template v-else-if="data">
					<section :aria-label="__('Waiting for you')">
						<h2 class="mb-1.5 text-xs font-medium uppercase tracking-wide text-ink-gray-5">
							{{ __("Waiting for you") }} <span v-if="groups.mine.length">· {{ groups.mine.length }}</span>
						</h2>
						<p v-if="!groups.mine.length" class="rounded-lg border border-dashed border-outline-gray-2 px-3 py-3 text-sm text-ink-gray-5">
							{{ __("Nothing waits for a decision.") }}
						</p>
						<ul v-else class="flex flex-col gap-2">
							<li v-for="change in groups.mine" :key="change.name">
								<DecisionRow :change="change" :implementation="implementation" :busy="busy === change.name" @act="(action) => act(change, action)" />
							</li>
						</ul>
					</section>

					<section v-if="groups.others.length" :aria-label="__('Waiting for the other side')">
						<h2 class="mb-1.5 text-xs font-medium uppercase tracking-wide text-ink-gray-5">
							{{ __("Waiting for the other side") }} · {{ groups.others.length }}
						</h2>
						<ul class="flex flex-col gap-2">
							<li v-for="change in groups.others" :key="change.name">
								<DecisionRow :change="change" :implementation="implementation" :busy="busy === change.name" @act="(action) => act(change, action)" />
							</li>
						</ul>
					</section>

					<section v-if="groups.history.length">
						<button
							type="button"
							class="mb-1.5 flex items-center gap-1 text-xs font-medium uppercase tracking-wide text-ink-gray-5 hover:text-ink-gray-8"
							:aria-expanded="showHistory"
							@click="showHistory = !showHistory"
						>
							<FeatherIcon :name="showHistory ? 'chevron-down' : 'chevron-right'" class="h-3.5 w-3.5" />
							{{ __("History") }} · {{ groups.history.length }}
						</button>
						<ul v-if="showHistory" class="flex flex-col gap-2">
							<li v-for="change in groups.history" :key="change.name">
								<DecisionRow :change="change" :implementation="implementation" />
							</li>
						</ul>
					</section>
				</template>
			</div>
		</div>

		<Dialog
			v-model="dialog.open"
			:options="{
				title: dialog.title,
				actions: [
					{ label: __('Cancel'), variant: 'subtle', onClick: () => (dialog.open = false) },
					{ label: dialog.confirm, variant: 'solid', loading: Boolean(busy), onClick: submitDialog },
				],
			}"
		>
			<template #body-content>
				<div class="flex flex-col gap-3">
					<p class="text-sm text-ink-gray-7">{{ dialog.target }}</p>
					<FormControl
						v-model="dialog.reason"
						type="textarea"
						:label="dialog.required ? __('Reason') : __('Reason (optional)')"
						:rows="3"
					/>
					<ErrorMessage :message="dialog.error" />
				</div>
			</template>
		</Dialog>
	</div>
</template>

<script setup>
import { computed, reactive, ref, watch } from "vue"
import { call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { notifySuccess } from "@spa/utils/notify.js"
import DecisionRow from "../components/DecisionRow.vue"
import MethodNote from "../components/MethodNote.vue"
import spaConfig from "../config"
import { current } from "../implementationStore.js"
import { ACTIONS, CHANGE_API, doneMessage, groupChanges, reasonFor } from "../utils/decisions.js"

const props = defineProps({
	implementation: { type: String, required: true },
})

const data = ref(null)
const loading = ref(false)
const error = ref("")
// the change whose decision is on its way, so its buttons wait
const busy = ref(null)
const showHistory = ref(false)

const note = {
	summary: __("Nothing in the agreed plan changes without both sides. Here you decide on proposals and confirm changes made directly."),
	details: [
		__("A proposal names new values and a reason. The other side agrees or rejects it; agreed, it is applied at once, or when its Planning meeting is submitted."),
		__("The side that proposed can withdraw it while the other side hasn't decided."),
		__("A change phamos made directly waits for the customer to confirm it. A disputed change stays as it is and goes on the next meeting's agenda."),
	],
}

const groups = computed(() => groupChanges(data.value?.changes, data.value?.side))

let requestId = 0
watch(
	() => props.implementation,
	() => {
		data.value = null
		load()
	},
	{ immediate: true }
)

async function load() {
	const id = ++requestId
	loading.value = true
	try {
		const result = await call(`${spaConfig.api}.get_changes`, { implementation: props.implementation })
		if (id !== requestId) return
		data.value = result
		// the sidebar's count comes with the Overview data; keep it in step with what is shown here
		if (current.name === props.implementation && current.data) current.data.decisions_waiting = result.waiting_count
	} catch (e) {
		if (id === requestId) error.value = e?.messages?.[0] || e?.message || __("Could not load the decisions")
	} finally {
		if (id === requestId) loading.value = false
	}
}

// --- Deciding ---------------------------------------------------------------------------------

const dialog = reactive({ open: false, title: "", confirm: "", target: "", reason: "", required: false, error: "", change: null, action: null })

const DIALOG_TEXT = {
	reject: () => ({ title: __("Reject the proposal"), confirm: __("Reject") }),
	withdraw: () => ({ title: __("Withdraw your proposal"), confirm: __("Withdraw") }),
	dispute: () => ({ title: __("Dispute the change"), confirm: __("Dispute") }),
}

function act(change, action) {
	if (!ACTIONS[action] || busy.value) return
	if (!reasonFor(action)) return send(change, action)
	Object.assign(dialog, {
		...DIALOG_TEXT[action](),
		open: true,
		target: `${__(change.change_type)} · ${change.target?.label || ""}`,
		reason: "",
		required: reasonFor(action) === "required",
		error: "",
		change,
		action,
	})
}

function submitDialog() {
	if (dialog.required && !dialog.reason.trim()) {
		dialog.error = __("Give a short reason.")
		return
	}
	send(dialog.change, dialog.action, dialog.reason.trim())
}

async function send(change, action, reason) {
	busy.value = change.name
	error.value = ""
	try {
		const status = await call(`${CHANGE_API}.${ACTIONS[action].method}`, { name: change.name, ...(reason !== undefined ? { reason } : {}) })
		dialog.open = false
		notifySuccess(doneMessage(action, status, __))
		await load()
	} catch (e) {
		const message = e?.messages?.[0] || e?.message || __("Could not save the decision")
		if (dialog.open) dialog.error = message
		else error.value = message
		await load()
	} finally {
		busy.value = null
	}
}
</script>
