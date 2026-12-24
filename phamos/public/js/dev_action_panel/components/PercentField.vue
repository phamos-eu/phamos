<script setup>
// A whole-number percentage, typed (#2407). Value Add also gets Less / More, 10 points per click
// (#2406); Percent Billable passes :buttons="false": 100 is the norm, lowering it stays possible by
// typing. The "%" stands outside the field, so nobody types it. Focus selects the number, so typing
// "35" replaces it (↑/↓ change it by one). The buttons are for the mouse and stay out of the tab
// order so a dialog is not longer to tab through.
import { computed } from "vue";
import { nudgePercent, parsePercent, PERCENT_NUDGE } from "../timesheetRating.js";

const props = defineProps({
  modelValue: { type: [Number, String], default: null },
  label: { type: String, default: "" },
  title: { type: String, default: "" },
  buttons: { type: Boolean, default: true },
});
const emit = defineEmits(["update:modelValue"]);
// Translated in the script: the Desk Vue apps give templates no __ (frappe's global).
const less = __("Less");
const more = __("More");

const parsed = computed(() => parsePercent(props.modelValue));
const invalid = computed(() => props.modelValue !== "" && props.modelValue !== null && parsed.value === null);

function onInput(e) {
  const text = e.target.value;
  const n = parsePercent(text);
  emit("update:modelValue", n === null ? text : n);
}
</script>

<template>
  <div class="pf">
    <input
      class="pf__input"
      :class="{ 'pf__input--invalid': invalid }"
      type="number"
      min="0"
      max="100"
      step="1"
      inputmode="numeric"
      :value="modelValue"
      :title="title"
      :aria-label="label"
      :aria-invalid="invalid"
      @focus="$event.target.select()"
      @input="onInput"
    />
    <span class="pf__unit" aria-hidden="true">%</span>
    <template v-if="buttons">
      <button
        type="button"
        tabindex="-1"
        class="pf__nudge"
        :title="`−${PERCENT_NUDGE}`"
        :disabled="parsed === 0"
        @click="emit('update:modelValue', nudgePercent(modelValue, -1))"
      >{{ less }}</button>
      <button
        type="button"
        tabindex="-1"
        class="pf__nudge"
        :title="`+${PERCENT_NUDGE}`"
        :disabled="parsed === 100"
        @click="emit('update:modelValue', nudgePercent(modelValue, 1))"
      >{{ more }}</button>
    </template>
  </div>
</template>

<style scoped>
.pf { display: flex; align-items: center; gap: 6px; }
.pf__input {
  width: 4em; height: 28px; padding: 0 6px;
  border: 1px solid var(--border-color); border-radius: var(--border-radius, 6px);
  background: var(--control-bg); color: var(--text-color); outline: 0;
  font-size: var(--text-sm, 13px); text-align: right; font-variant-numeric: tabular-nums; -moz-appearance: textfield;
}
.pf__input:focus { border-color: var(--primary, var(--blue-500)); }
.pf__input--invalid { border-color: var(--red-500); }
.pf__input::-webkit-outer-spin-button, .pf__input::-webkit-inner-spin-button { -webkit-appearance: none; margin: 0; }
.pf__unit { font-size: var(--text-sm, 13px); color: var(--text-muted); }
.pf__nudge {
  height: 24px; padding: 0 8px; border: 1px solid var(--border-color);
  border-radius: var(--border-radius-sm, 4px); background: var(--fg-color); color: var(--text-muted);
  font-size: var(--text-xs, 12px); cursor: pointer;
}
.pf__nudge:first-of-type { margin-left: 4px; }
.pf__nudge:hover:not(:disabled) { color: var(--text-color); border-color: var(--gray-500); }
.pf__nudge:disabled { opacity: 0.5; cursor: default; }
</style>
