<template>
	<!-- My open GitLab issues with the label "Working" (#2490), P:1 first; + puts one on today. -->
	<section class="space-y-1" data-testid="my-gitlab">
		<div class="flex items-center gap-2 text-xs text-ink-gray-5">
			<span class="flex-1 font-medium">{{ __("GitLab, in work") }}</span>
			<span v-if="data && data.total > data.rows.length" class="tabular-nums">{{ __("{0} of {1}", [data.rows.length, data.total]) }}</span>
		</div>
		<p v-if="failed" class="text-xs text-ink-gray-5">{{ __("Your GitLab issues could not be loaded.") }}</p>
		<p v-else-if="!data" class="text-xs text-ink-gray-5">{{ __("Loading…") }}</p>
		<p v-else-if="!data.total" class="text-xs text-ink-gray-5">{{ __("No issue of yours has the label Working.") }}</p>
		<ul v-else>
			<li v-for="issue in data.rows" :key="issue.name" class="-mx-1.5 flex items-center gap-2 rounded-md px-1.5 py-1 hover:bg-surface-gray-2" data-testid="my-gitlab-issue">
				<span v-if="issue.priority" class="flex-shrink-0 rounded bg-surface-gray-3 px-1 text-[11px] text-ink-gray-7">P:{{ issue.priority }}</span>
				<component
					:is="issue.url ? 'a' : 'span'"
					:href="issue.url || undefined"
					target="_blank"
					rel="noopener"
					class="min-w-0 flex-1 truncate"
					:class="{ 'hover:underline': issue.url }"
					:title="`#${issue.issue_id} ${issue.title}`"
				>{{ issue.title }}</component>
				<span v-if="issue.overdue" class="flex-shrink-0 text-xs text-ink-red-4">{{ __("overdue") }}</span>
				<FeatherIcon v-if="issue.planned" name="check" class="mx-1 h-3.5 w-3.5 flex-shrink-0 text-ink-gray-5" :title="__('On today\'s priorities')" data-testid="my-gitlab-planned" />
				<button
					v-else-if="!today.closed"
					type="button"
					class="flex h-6 w-6 flex-shrink-0 items-center justify-center rounded text-ink-gray-6 hover:bg-surface-gray-3 hover:text-ink-gray-9"
					:title="__('Put it on today')"
					:aria-label="__('Put {0} on today', [issue.title])"
					:disabled="Boolean(busy)"
					data-testid="my-gitlab-plan"
					@click="plan(issue)"
				>
					<FeatherIcon name="plus" class="h-3.5 w-3.5" />
				</button>
			</li>
		</ul>
	</section>
</template>

<script setup>
import { onMounted, ref } from "vue"
import { call, FeatherIcon } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { notify } from "@spa/utils/notify.js"
import { planGitlabIssue, today } from "../todayStore.js"

const data = ref(null)
const failed = ref(false)
const busy = ref("")

async function plan(issue) {
	busy.value = issue.name
	try {
		await planGitlabIssue(issue.name)
		issue.planned = true
	} catch (e) {
		notify.error(e?.messages?.[0] || e?.message || __("That did not work."))
	} finally {
		busy.value = ""
	}
}

onMounted(async () => {
	try {
		data.value = await call("phamos.api.ophice_today.get_gitlab_in_work")
	} catch {
		failed.value = true
	}
})
</script>
