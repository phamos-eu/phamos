<template>
	<!--
		A chat I just had can still be burned by the two of us together (#2057; PM, 2026-12-23). Left
		alone it is kept, so this stays out of the way: a small flame whose ring runs out. A click asks
		"Burn it?". Only when the other one wants to burn it does it unfold by itself, as a question.
	-->
	<div class="relative flex text-ink-gray-9" data-testid="burn-notice" :data-state="notice.state || (open ? 'open' : 'small')">
		<div
			v-if="notice.state === 'burned'"
			class="ophice-card flex items-center gap-2 whitespace-nowrap px-3 py-1.5 text-xs"
			role="status"
			data-testid="burn-done"
		>
			🔥 {{ __("The chat with {0} is gone.", [firstName]) }}
		</div>
		<button
			v-else-if="!open"
			type="button"
			class="burn-flame"
			:class="{ 'burn-flame--asked': notice.burn_by_me || notice.burn_by_peer }"
			:style="{ '--share': share }"
			:title="flameTitle"
			:aria-label="flameTitle"
			data-testid="burn-flame"
			@click.stop="unfold"
		>
			<span class="burn-flame__icon" aria-hidden="true">🔥</span>
		</button>
		<div v-else ref="card" tabindex="-1" class="ophice-card w-64 p-3 text-sm outline-none" role="dialog" :aria-label="title" data-testid="burn-question" @keydown.esc.stop.prevent="fold">
			<div class="flex items-start gap-2">
				<UserAvatar :name="notice.with" :label="notice.full_name" :image="notice.user_image" size="sm" />
				<p class="min-w-0 flex-1 font-medium">{{ title }}</p>
				<button
					type="button"
					class="rounded p-0.5 text-ink-gray-5 hover:bg-surface-gray-2"
					:title="__('Close: the chat is kept unless you both burn it')"
					data-testid="burn-fold"
					@click.stop="fold"
				>
					<FeatherIcon name="x" class="h-3.5 w-3.5" />
				</button>
			</div>
			<p class="pb-2 pt-1 text-xs text-ink-gray-6">{{ hint }}</p>
			<div class="flex gap-1.5">
				<Button v-if="!notice.burn_by_me" size="sm" variant="subtle" theme="red" :disabled="notice.busy" data-testid="burn-yes" @click.stop="$emit('answer', true)">
					{{ __("Burn") }}
				</Button>
				<Button size="sm" variant="subtle" :disabled="notice.busy" data-testid="burn-keep" @click.stop="$emit('answer', false)">
					{{ __("Keep") }}
				</Button>
			</div>
		</div>
	</div>
</template>

<script setup>
import { computed, nextTick, ref, watch } from "vue"
import { Button, FeatherIcon } from "frappe-ui"
import UserAvatar from "@spa/components/UserAvatar.vue"
import { __ } from "@spa/utils/i18n.js"

const props = defineProps({
	/** { with, full_name, user_image, deadline (ms), total (s), burn_by_me, burn_by_peer, busy, state } */
	notice: { type: Object, required: true },
	/** Date.now(), ticking while notices run */
	now: { type: Number, required: true },
})
defineEmits(["answer"])

const open = ref(props.notice.burn_by_peer && !props.notice.burn_by_me)
// The other one asks: unfold once. I answered: out of the way again.
watch(
	() => props.notice.burn_by_peer,
	(asks) => asks && !props.notice.burn_by_me && (open.value = true)
)
watch(
	() => props.notice.burn_by_me,
	(mine) => mine && (open.value = false)
)
const card = ref(null)
/** Opened by me: the card gets the keyboard, so Esc closes it. Opened by the other's question it does not. */
async function unfold() {
	open.value = true
	await nextTick()
	card.value?.focus({ preventScroll: true })
}
function fold() {
	open.value = false
}

const firstName = computed(() => (props.notice.full_name || "").split(" ")[0] || props.notice.full_name)
const left = computed(() => Math.max(0, props.notice.deadline - props.now) / 1000)
const share = computed(() => Math.min(1, left.value / (props.notice.total || 600)))
const minutes = computed(() => Math.max(1, Math.ceil(left.value / 60)))

const title = computed(() => {
	const { burn_by_me: mine, burn_by_peer: theirs } = props.notice
	if (theirs && !mine) return __("{0} would like to burn your last chat", [firstName.value])
	if (mine) return __("Waiting for {0}", [firstName.value])
	return __("Burn your chat with {0}?", [firstName.value])
})
const hint = computed(() =>
	props.notice.burn_by_me
		? __("Without an answer the chat stays in your direct messages.")
		: __("Deleted for good, only if you both want it. Otherwise it stays in your direct messages.")
)
const flameTitle = computed(() =>
	props.notice.burn_by_me || props.notice.burn_by_peer
		? title.value
		: __("Your chat with {0} is kept. You can still burn it together for {1} min.", [firstName.value, minutes.value])
)
</script>

<style scoped>
/* Quiet: small and grey, the ring shows how long it can still be burned. */
.burn-flame {
	display: flex;
	align-items: center;
	justify-content: center;
	width: 26px;
	height: 26px;
	border-radius: 9999px;
	opacity: 0.75;
	background:
		radial-gradient(closest-side, var(--surface-white) 84%, transparent 86%),
		conic-gradient(var(--ring, var(--ink-gray-5)) calc(var(--share) * 360deg), var(--surface-gray-3) 0);
	box-shadow: 0 2px 6px rgb(0 0 0 / 0.25);
}
.burn-flame:hover,
.burn-flame:focus-visible {
	opacity: 1;
}
.burn-flame__icon {
	font-size: 12px;
	line-height: 1;
	filter: grayscale(1);
}
.burn-flame:hover .burn-flame__icon,
.burn-flame--asked .burn-flame__icon {
	filter: none;
}
.burn-flame--asked {
	--ring: #f97316;
	opacity: 1;
}
</style>
