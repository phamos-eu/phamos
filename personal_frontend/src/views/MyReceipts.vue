<template>
	<div
		class="relative flex h-full min-h-0 bg-surface-gray-1"
		@dragenter="onDrag"
		@dragover="onDrag"
		@dragleave="onDragLeave"
		@drop="onDrop"
	>
		<div
			v-if="dragging"
			class="pointer-events-none absolute inset-3 z-10 flex items-center justify-center rounded-lg border-2 border-dashed border-outline-gray-4 bg-surface-white/90 text-base font-medium text-ink-gray-8"
		>
			{{ __("Drop to hand in to accounting") }}
		</div>
		<!-- On a phone the open receipt takes the whole page; from lg on it opens beside the list. -->
		<div class="h-full min-h-0 flex-1 overflow-y-auto p-5" :class="name ? 'hidden lg:block' : ''">
			<div class="flex flex-col gap-5">
				<div class="flex flex-wrap items-start justify-between gap-3">
					<div>
						<h1 class="text-lg font-semibold text-ink-gray-9">{{ __("Accounting Receipt") }}</h1>
						<p class="text-sm text-ink-gray-6">{{ __("Your invoices and expenses, and where accounting stands with them.") }}</p>
					</div>
					<Button v-if="hasReceiptAccess()" variant="solid" @click="picker.click()">{{ __("Hand in") }}</Button>
					<input ref="picker" type="file" multiple class="hidden" :accept="RECEIPT_ACCEPT" @change="onPicked" />
				</div>

				<div v-if="myReceipts.error" class="rounded-lg border border-outline-gray-2 bg-surface-red-1 p-4 text-sm text-ink-red-4">
					{{ myReceipts.error }}
				</div>
				<div v-else-if="!myReceipts.loaded" class="flex min-h-64 items-center justify-center text-sm text-ink-gray-5">
					{{ __("Loading your receipts…") }}
				</div>
				<p v-else-if="!hasReceiptAccess()" class="text-sm text-ink-gray-5">
					{{
						myReceipts.data?.enabled
							? __("Your user has no active Employee record, so there are no receipts to show.")
							: __("Accounting Receipts are not switched on in the Personal Cockpit.")
					}}
				</p>
				<section v-else class="rounded-lg border border-outline-gray-2 bg-surface-white">
					<p v-if="!receipts.length" class="px-4 py-6 text-sm text-ink-gray-5">
						{{ __("Drop an invoice or an expense receipt here, or choose Hand in. PDF, JPG or PNG.") }}
					</p>
					<ul v-else ref="list" class="divide-y divide-outline-gray-1" @keydown="onListKey">
						<li v-for="row in receipts" :key="row.name">
							<button
								type="button"
								class="flex w-full flex-wrap items-center justify-between gap-3 px-4 py-3 text-left hover:bg-surface-gray-1 focus:outline-none focus-visible:bg-surface-gray-2"
								:class="row.name === name ? 'bg-surface-gray-2' : ''"
								:aria-current="row.name === name || undefined"
								:data-receipt="row.name"
								@click="open(row.name)"
							>
								<div class="min-w-0 grow basis-40">
									<div class="truncate text-sm font-medium text-ink-gray-9">{{ row.title || row.name }}</div>
									<div class="mt-0.5 truncate text-xs text-ink-gray-6">
										{{ formatDate((row.posting_date || row.creation).slice(0, 10)) }}
										<template v-if="row.supplier_name"> · {{ row.supplier_name }}</template>
									</div>
								</div>
								<div class="flex flex-wrap items-center gap-x-3 gap-y-1">
									<span v-if="row.sum" class="text-sm tabular-nums text-ink-gray-8">{{ formatMoney(row.sum, row.currency) }}</span>
									<Badge
										:label="row.status"
										size="sm"
										variant="subtle"
										:theme="receiptStatusTheme(row.status)"
										class="shrink-0 whitespace-nowrap"
										:title="receiptStatusHelp(row.status)"
									/>
								</div>
							</button>
						</li>
					</ul>
				</section>
			</div>
		</div>

		<aside
			v-if="name"
			class="flex h-full w-full shrink-0 flex-col overflow-y-auto bg-surface-white p-5 lg:w-1/2 lg:border-l lg:border-outline-gray-2"
			:aria-label="__('Receipt details')"
		>
			<div class="flex items-start justify-between gap-3">
				<h2 class="min-w-0 break-words text-base font-semibold text-ink-gray-9">{{ detail?.title || name }}</h2>
				<Button variant="ghost" :aria-label="__('Close')" @click="close">
					<FeatherIcon name="x" class="h-4 w-4" />
				</Button>
			</div>

			<p v-if="detailError" class="mt-4 text-sm text-ink-red-4">{{ detailError }}</p>
			<p v-else-if="!detail" class="mt-4 text-sm text-ink-gray-5">{{ __("Loading…") }}</p>
			<template v-else>
				<div class="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
					<Badge :label="detail.status" size="sm" variant="subtle" :theme="receiptStatusTheme(detail.status)" />
					<span class="text-sm text-ink-gray-7">{{ receiptStatusHelp(detail.status) }}</span>
				</div>
				<div class="mt-3 flex flex-wrap gap-2 empty:hidden">
					<IssueChatButton
						doctype="Accounting Receipt"
						:record-name="detail.name"
						:subject="detail.title"
						:status="detail.status"
						:api="spaConfig.api"
					/>
					<Button v-if="detail.can_revoke" variant="subtle" theme="red" :loading="revoking" @click="revoke">
						{{ __("Revoke") }}
					</Button>
				</div>
				<p v-if="detail.cancel_reason" class="mt-1 text-sm text-ink-gray-7">
					{{ __("Reason: {0}", [__(detail.cancel_reason)]) }}
				</p>

				<template v-if="detail.file">
					<iframe
						v-if="detail.file.content_type === 'application/pdf'"
						:src="fileUrl"
						:title="detail.file.file_name"
						class="mt-4 h-[60vh] w-full shrink-0 rounded border border-outline-gray-2 bg-surface-white"
					/>
					<img
						v-else-if="detail.file.content_type"
						:src="fileUrl"
						:alt="detail.file.file_name"
						class="mt-4 max-h-[60vh] w-full shrink-0 rounded border border-outline-gray-2 object-contain"
					/>
					<a
						:href="fileUrl"
						target="_blank"
						rel="noopener"
						class="mt-2 inline-flex items-center gap-1 self-start text-sm text-ink-gray-7 underline hover:text-ink-gray-9"
					>
						<FeatherIcon name="external-link" class="h-3.5 w-3.5" />
						{{ detail.file.file_name }}
					</a>
				</template>

				<dl class="mt-4 grid grid-cols-1 gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
					<div v-for="field in detail.fields" :key="field.fieldname" :class="isLong(field) ? 'sm:col-span-2' : ''">
						<dt class="text-xs text-ink-gray-5">{{ field.label }}</dt>
						<dd class="max-h-48 overflow-y-auto whitespace-pre-line break-words text-ink-gray-9">{{ display(field) }}</dd>
					</div>
				</dl>

				<section v-if="detail.comments.length" class="mt-5">
					<h3 class="text-xs text-ink-gray-5">{{ __("Your comment") }}</h3>
					<p v-for="(entry, index) in detail.comments" :key="index" class="mt-1 whitespace-pre-line break-words text-sm text-ink-gray-9">{{ entry.text }}</p>
				</section>

				<section v-if="detail.items.length" class="mt-5">
					<h3 class="text-xs text-ink-gray-5">{{ __("Items") }}</h3>
					<ul class="mt-1 divide-y divide-outline-gray-1 text-sm">
						<li v-for="(item, index) in detail.items" :key="index" class="flex justify-between gap-3 py-2">
							<span class="min-w-0 break-words text-ink-gray-9">{{ item.item_name }}</span>
							<span class="shrink-0 tabular-nums text-ink-gray-8">{{ formatMoney(item.amount, detail.currency) }}</span>
						</li>
					</ul>
				</section>
			</template>
		</aside>

		<HandInReceiptDialog :files="chosen" @close="chosen = []" @show="onShow" @handed-in="onHandedIn" />
	</div>
</template>

<script setup>
// My Accounting Receipts (#2297): the receipts whose employee is me. Files are handed in by dropping
// them anywhere on the page or with the button (#2298); after that a receipt is read only. The list stays in
// place; a receipt opens beside it with its file. Arrow keys move through the list, Esc closes.
// Status names are not translated: the PM wants the names accounting works with (#2295).
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { useRouter } from "vue-router"
import { Badge, call } from "frappe-ui"
import { formatMoney } from "@spa/contracts/contractFormat.js"
import IssueChatButton from "@spa/components/IssueChatButton.vue"
import { formatDate, formatDatetime } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import { notify } from "@spa/utils/notify.js"
import spaConfig from "@/config"
import HandInReceiptDialog from "../components/HandInReceiptDialog.vue"
import { RECEIPT_ACCEPT, draggedFiles, receiptToOpen } from "../receiptHandIn.js"
import { receiptStatusHelp, receiptStatusTheme } from "../receiptStatus.js"
import { hasReceiptAccess, loadMyReceipts, myReceipts, receiptFileUrl } from "../receiptsStore.js"

const props = defineProps({ name: { type: String, default: "" } })
const router = useRouter()
const list = ref(null)
const detail = ref(null)
const detailError = ref("")
const revoking = ref(false)
const picker = ref(null)
const chosen = ref([])
const dragging = ref(false)

const receipts = computed(() => myReceipts.data?.receipts || [])
const fileUrl = computed(() => receiptFileUrl(props.name))

const LONG_FIELDTYPES = ["Text Editor", "Small Text", "Long Text", "Text"]

function isLong(field) {
	return LONG_FIELDTYPES.includes(field.fieldtype)
}

function display(field) {
	if (field.fieldtype === "Date") return formatDate(field.value)
	if (field.fieldtype === "Datetime") return formatDatetime(field.value)
	if (field.fieldtype === "Check") return __("Yes")
	if (field.fieldtype === "Select") return __(field.value)
	if (field.fieldtype === "Percent") return `${Math.round(field.value)} %`
	if (field.fieldtype === "Currency") {
		// the company-currency amount carries no currency of its own
		return field.fieldname === "sum_in_company_currency" ? formatMoney(field.value) : formatMoney(field.value, detail.value.currency)
	}
	return field.value
}

function open(name) {
	const target = { name: "MyReceiptDetail", params: { name } }
	// moving on inside the list must not fill the browser history
	return props.name ? router.replace(target) : router.push(target)
}

function close() {
	const name = props.name
	return router.push({ name: "MyReceipts" }).then(() => nextTick(() => focusRow(name)))
}

function focusRow(name) {
	list.value?.querySelector(`[data-receipt="${CSS.escape(name)}"]`)?.focus()
}

function onPicked(event) {
	chosen.value = Array.from(event.target.files)
	event.target.value = "" // the same file can be chosen again
}

function onDrag(event) {
	if (!hasReceiptAccess() || !draggedFiles(event)) return
	event.preventDefault()
	dragging.value = !chosen.value.length
}

function onDragLeave(event) {
	// moving between elements of the page also leaves one; only leaving the page counts
	if (!event.currentTarget.contains(event.relatedTarget)) dragging.value = false
}

function onDrop(event) {
	if (!hasReceiptAccess() || !draggedFiles(event)) return
	event.preventDefault()
	dragging.value = false
	if (!chosen.value.length) chosen.value = Array.from(event.dataTransfer.files)
}

function onShow(name) {
	chosen.value = []
	open(name)
}

async function onHandedIn(names, refused) {
	notify.success(names.length === 1 ? __("Handed in to accounting") : __("{0} receipts handed in to accounting", [names.length]))
	const name = receiptToOpen(names, refused)
	if (name) open(name)
	await loadMyReceipts()
}

async function revoke() {
	if (!window.confirm(__("Revoke this receipt? Accounting then no longer works on it. This cannot be undone."))) return
	const name = props.name
	revoking.value = true
	try {
		const data = await call(`${spaConfig.api}.revoke_receipt`, { name })
		if (props.name === name) detail.value = data
		notify.success(__("Receipt revoked"))
	} catch (e) {
		notify.error(__("Could not revoke the receipt"), e?.messages?.[0] || e?.message || "")
	} finally {
		revoking.value = false
		loadMyReceipts()
	}
}

function onListKey(event) {
	const step = { ArrowDown: 1, ArrowUp: -1 }[event.key]
	if (!step) return
	const current = event.target.closest?.("[data-receipt]")?.dataset.receipt
	const next = receipts.value[receipts.value.findIndex((r) => r.name === current) + step]
	event.preventDefault()
	if (!next) return
	focusRow(next.name)
	if (props.name) open(next.name)
}

function onKey(event) {
	if (event.key !== "Escape" || !props.name || event.defaultPrevented) return
	// a dialog on top closes first
	if (document.querySelector("[role='dialog']")) return
	close()
}

watch(
	() => props.name,
	async (name) => {
		detail.value = null
		detailError.value = ""
		if (!name) return
		try {
			const data = await call(`${spaConfig.api}.get_my_receipt`, { name })
			// a faster click may have opened another receipt meanwhile
			if (props.name === name) detail.value = data
		} catch (e) {
			if (props.name === name) detailError.value = e?.messages?.[0] || e?.message || __("Could not load the receipt")
		}
	},
	{ immediate: true }
)

onMounted(() => {
	loadMyReceipts()
	document.addEventListener("keydown", onKey)
})
onBeforeUnmount(() => document.removeEventListener("keydown", onKey))
</script>
