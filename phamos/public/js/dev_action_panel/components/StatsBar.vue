<script setup>
const props = defineProps({ stats: Object });

function fmt(s) {
  if (!s) return "0s";
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  if (h) return `${h}h ${String(m).padStart(2,"0")}m ${String(sec).padStart(2,"0")}s`;
  if (m) return `${m}m ${String(sec).padStart(2,"0")}s`;
  return `${sec}s`;
}
function nonBill(period) {
  return Math.max(0, (period?.total_seconds || 0) - (period?.billable_seconds || 0));
}

// On-time booking bar, as in the Project Action Panel (#1965): share of the period's
// Timesheet Records booked on time (green), later that day (amber) or on another day (red).
function onTime(period) {
  return period?.on_time || { green: 0, amber: 0, red: 0 };
}
function onTimeStyle(period) {
  const o = onTime(period);
  if (!(o.green + o.amber + o.red)) return {};
  const amberStop = o.green + o.amber;
  return {
    background: `linear-gradient(to right, green 0%, green ${o.green}%, orange ${o.green}%, orange ${amberStop}%, red ${amberStop}%, red 100%)`,
  };
}
function onTimeTitle(period) {
  const o = onTime(period);
  return `Green: ${o.green}% | Amber: ${o.amber}% | Red: ${o.red}%`;
}

// Share of the person's own entries with time outside the working day of phamos Settings (#371).
// A bar of its own: these entries are also green, amber or red in the bar above.
function outsideTitle(period) {
  const day = props.stats?.working_day || {};
  return __("Outside the working day ({0} to {1}): {2}% of your entries", [
    day.start, day.end, period?.outside_working_day || 0,
  ]);
}

const PERIODS = [
  { key: "today", label: "Today" },
  { key: "week",  label: "This Week" },
  { key: "month", label: "This Month" },
];
</script>

<template>
  <div v-if="stats" class="sc">
    <div v-for="p in PERIODS" :key="p.key" class="sc__card" :title="onTimeTitle(stats[p.key])">
      <div class="sc__head">
        <span class="sc__label">{{ p.label }}</span>
        <span class="sc__total">{{ fmt(stats[p.key]?.total_seconds) }}</span>
      </div>
      <div class="sc__foot">
        <span class="sc__pill sc__pill--bill">{{ fmt(stats[p.key]?.billable_seconds) }} billable</span>
        <span class="sc__pill">{{ fmt(nonBill(stats[p.key])) }} non-billable</span>
      </div>
      <div class="sc__bar" :style="onTimeStyle(stats[p.key])"></div>
      <div
        class="sc__outside"
        role="img"
        :title="outsideTitle(stats[p.key])"
        :aria-label="outsideTitle(stats[p.key])"
      >
        <div class="sc__outside-share" :style="{ width: `${stats[p.key]?.outside_working_day || 0}%` }"></div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.sc {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 0;
  border-bottom: 1px solid var(--border-color);
  background: var(--card-bg);
  flex-shrink: 0;
}

.sc__card {
  padding: 14px 20px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  border-right: 1px solid var(--border-color);
}
.sc__card:last-child { border-right: none; }

/* Head */
.sc__head { display: flex; align-items: baseline; justify-content: space-between; }
.sc__label {
  font-size: 11px; font-weight: 700; text-transform: uppercase;
  letter-spacing: 0.07em; color: var(--text-muted);
}
.sc__total {
  font-size: 20px; font-weight: 700; color: var(--text-color);
  letter-spacing: -0.03em; font-variant-numeric: tabular-nums;
}

/* Billable / non-billable */
.sc__foot { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.sc__pill { font-size: 11.5px; color: var(--text-muted); }
.sc__pill--bill { color: var(--text-color); font-weight: 600; }

/* On-time booking bar (#1965), as in the Project Action Panel; empty when no records */
.sc__bar { height: 6px; border-radius: 3px; background: var(--control-bg); }

/* Outside the working day (#371): thinner, right under the bar above */
.sc__outside { height: 4px; margin-top: -4px; border-radius: 2px; background: var(--control-bg); overflow: hidden; }
.sc__outside-share { height: 100%; background: var(--blue-500, #0289f7); }
</style>
