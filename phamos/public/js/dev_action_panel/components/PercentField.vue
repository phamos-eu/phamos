<script setup>
// A whole-number percentage, typed or set with one click on a step from Phamos Settings (#2407).
// Keyboard: Tab reaches only the number field, which selects its value so typing replaces it
// (or ↑/↓ by one); the steps are for the mouse
// and stay out of the tab order so a dialog is not ten tab stops longer.
import { computed } from "vue";
import { parsePercent } from "../timesheetRating.js";
import { usePercentSteps } from "../percentSteps.js";

const props = defineProps({
  modelValue: { type: [Number, String], default: null },
  label: { type: String, default: "" },
  title: { type: String, default: "" },
  // Percent Billable shows no steps: 100 is the norm, lowering it stays possible by typing (#2406).
  steps: { type: Boolean, default: true },
});
const emit = defineEmits(["update:modelValue"]);

const stepValues = usePercentSteps();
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
    <div class="pf__box" :class="{ 'pf__box--invalid': invalid }">
      <input
        class="pf__input"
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
      <span class="pf__unit">%</span>
    </div>
    <div v-if="steps" class="pf__steps" role="group" :aria-label="label">
      <button
        v-for="step in stepValues"
        :key="step"
        type="button"
        tabindex="-1"
        class="pf__step"
        :class="{ 'pf__step--active': parsed === step }"
        :aria-pressed="parsed === step"
        @click="emit('update:modelValue', step)"
      >{{ step }}</button>
    </div>
  </div>
</template>

<style scoped>
.pf { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.pf__box {
  display: flex; align-items: center; gap: 2px; height: 28px; padding: 0 6px;
  border: 1px solid var(--border-color); border-radius: var(--border-radius, 6px);
  background: var(--control-bg); color: var(--text-color);
}
.pf__box:focus-within { border-color: var(--primary, var(--blue-500)); }
.pf__box--invalid { border-color: var(--red-500); }
.pf__input {
  width: 3.2em; border: 0; outline: 0; background: transparent; color: inherit;
  font-size: var(--text-sm, 13px); text-align: right; -moz-appearance: textfield;
}
.pf__input::-webkit-outer-spin-button, .pf__input::-webkit-inner-spin-button { -webkit-appearance: none; margin: 0; }
.pf__unit { font-size: var(--text-xs, 12px); color: var(--text-muted); }
.pf__steps { display: inline-flex; flex-wrap: wrap; gap: 2px; }
.pf__step {
  min-width: 30px; height: 24px; padding: 0 6px; border: 1px solid var(--border-color);
  border-radius: var(--border-radius-sm, 4px); background: var(--fg-color); color: var(--text-muted);
  font-size: var(--text-xs, 12px); font-variant-numeric: tabular-nums; cursor: pointer;
}
.pf__step:hover { color: var(--text-color); border-color: var(--gray-500); }
.pf__step--active {
  background: var(--primary, var(--blue-500)); border-color: var(--primary, var(--blue-500)); color: var(--white, #fff);
}
</style>
