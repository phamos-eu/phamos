<template>
	<Dialog
		:model-value="open"
		:options="{ title: __('Hand in to accounting'), size: 'lg' }"
		@update:model-value="!saving && emit('close')"
	>
		<template #body-content>
			<div class="space-y-4">
				<ul class="divide-y divide-outline-gray-1 rounded-md border border-outline-gray-2">
					<li v-for="row in rows" :key="row.id" class="flex items-start gap-3 px-3 py-2 text-sm">
						<FeatherIcon name="file" class="mt-0.5 h-4 w-4 shrink-0 text-ink-gray-5" />
						<div class="min-w-0 flex-1">
							<div class="truncate text-ink-gray-9">{{ row.file.name }}</div>
							<div v-if="row.problem" class="text-xs text-ink-red-4" role="alert">
								{{ row.problem }}
								<button v-if="row.receipt" type="button" class="underline" @click="emit('show', row.receipt)">
									{{ __("Show receipt") }}
								</button>
							</div>
						</div>
						<Button variant="ghost" size="sm" :disabled="saving" :aria-label="__('Remove {0}', [row.file.name])" @click="remove(row)">
							<FeatherIcon name="x" class="h-3.5 w-3.5" />
						</Button>
					</li>
				</ul>
				<p v-if="rows.length > 1" class="text-xs text-ink-gray-6">{{ __("Each file becomes a receipt of its own.") }}</p>
				<div ref="commentBox">
					<FormControl
						v-model="comment"
						type="textarea"
						size="sm"
						:rows="3"
						:maxlength="2000"
						:label="__('Comment for accounting (optional)')"
					/>
				</div>
				<p class="text-xs text-ink-gray-6">{{ __("After handing in, the receipt cannot be changed. You can revoke it until accounting starts on it.") }}</p>
				<div class="flex justify-end gap-2">
					<Button variant="ghost" :disabled="saving" @click="emit('close')">{{ __("Cancel") }}</Button>
					<Button variant="solid" :loading="saving" :disabled="!ready.length" @click="handIn">{{ __("Hand in") }}</Button>
				</div>
			</div>
		</template>
	</Dialog>
</template>

<script setup>
// Hand files in to accounting (#2298). The files are chosen before the dialog opens. A file that
// is refused stays in the dialog with the reason; the others are handed in.
import { computed, ref, watch } from "vue"
import { __ } from "@spa/utils/i18n.js"
import { fileProblem, handInFile } from "../receiptHandIn.js"

const props = defineProps({ files: { type: Array, default: () => [] } })
const emit = defineEmits(["close", "show", "handed-in"])

const rows = ref([])
const comment = ref("")
const commentBox = ref(null)
const saving = ref(false)
const open = computed(() => props.files.length > 0)
// Otherwise the dialog focuses its first button, and Enter would close it.
watch(commentBox, (box) => box && setTimeout(() => box.querySelector("textarea")?.focus(), 50))
const ready = computed(() => rows.value.filter((row) => !row.problem || row.retry))

watch(
	() => props.files,
	(files) => {
		rows.value = files.map((file, id) => ({ id, file, problem: fileProblem(file), receipt: null }))
		if (files.length) comment.value = ""
	},
	{ immediate: true }
)

function remove(row) {
	rows.value = rows.value.filter((other) => other !== row)
	if (!rows.value.length) emit("close")
}

async function handIn() {
	if (saving.value) return
	saving.value = true
	const receipts = []
	// one after the other, so the same file chosen twice is noticed
	for (const row of ready.value) {
		row.problem = null
		row.retry = false
		try {
			const result = await handInFile(row.file, comment.value)
			if (result.receipt) {
				receipts.push(result.receipt)
				rows.value = rows.value.filter((other) => other.id !== row.id)
			} else {
				row.problem = __("Accounting already has this file.")
				row.receipt = result.duplicate_of
			}
		} catch (e) {
			row.problem = e?.message || __("Could not hand in the file")
			row.retry = true // a lost connection: "Hand in" tries again
		}
	}
	saving.value = false
	if (receipts.length) emit("handed-in", receipts, rows.value.length)
	if (!rows.value.length) emit("close")
}
</script>
