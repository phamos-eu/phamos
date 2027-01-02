// The ranges of hours as a chart (#2588): one bar per line, on the configuration and in the report "Estimates by Module".
// Thin line: lowest to highest estimate. Bar: optimistic to conservative. Mark: overall average.
// All rows share one scale, so they must be in the same unit.
(() => {
	if (window.phamos_estimate_chart) return;

	const esc = (text) => frappe.utils.escape_html(String(text ?? ""));
	const number = (value) => format_number(value, null, Number.isInteger(value) ? 0 : 1);

	const STYLE = `<style>
		.estimate-chart { --range: #257de0; --spread: #84b9f3; --surface: var(--fg-color, #fff); padding: 12px 15px; font-size: var(--text-sm); }
		[data-theme="dark"] .estimate-chart { --range: #338ced; --spread: #1757ac; }
		.estimate-chart .ec-legend { display: flex; flex-wrap: wrap; gap: 4px 20px; margin-bottom: 8px; color: var(--text-muted); }
		.estimate-chart .ec-key { display: inline-block; position: relative; width: 22px; height: 12px; margin-right: 6px; vertical-align: -2px; }
		.estimate-chart .ec-row { display: grid; grid-template-columns: minmax(110px, 30%) 1fr 90px; gap: 12px; align-items: center; padding: 4px 0; }
		.estimate-chart .ec-row:focus-visible, .estimate-chart .ec-row[tabindex]:hover { background: var(--bg-light-gray, rgba(128, 128, 128, 0.1)); outline: none; }
		.estimate-chart .ec-track { position: relative; height: 22px; }
		.estimate-chart .ec-grid { position: absolute; top: -4px; bottom: -4px; width: 1px; background: var(--border-color); }
		.estimate-chart .ec-spread, .estimate-chart .ec-range, .estimate-chart .ec-average { position: absolute; top: 50%; transform: translateY(-50%); }
		.estimate-chart .ec-spread { height: 2px; min-width: 2px; background: var(--spread); }
		.estimate-chart .ec-range { height: 12px; min-width: 3px; border-radius: 4px; background: var(--range); }
		.estimate-chart .ec-average { width: 2px; height: 18px; margin-left: -1px; background: var(--text-color); box-shadow: 0 0 0 2px var(--surface); }
		.estimate-chart .ec-axis { height: 16px; color: var(--text-muted); }
		.estimate-chart .ec-axis span { position: absolute; transform: translateX(-50%); }
		.estimate-chart .ec-tip { position: fixed; z-index: 1050; pointer-events: none; padding: 8px 10px; border-radius: 6px;
			background: var(--surface); border: 1px solid var(--border-color); box-shadow: var(--shadow-base); }
		.estimate-chart .ec-tip td { padding: 1px 0 1px 10px; text-align: right; } .estimate-chart .ec-tip td:first-child { padding-left: 0; text-align: left; }
		@media (max-width: 767px) {
			.estimate-chart .ec-row { grid-template-columns: 1fr 80px; gap: 4px 12px; }
			.estimate-chart .ec-row > :first-child { grid-column: 1 / -1; }
		}
	</style>`;

	// the top of the scale and the step between its lines, in round numbers
	function scale(highest) {
		const rough = (highest || 1) / 4;
		const power = 10 ** Math.floor(Math.log10(rough));
		const step = [1, 2, 5, 10].find((factor) => factor * power >= rough) * power;
		return { step, top: Math.ceil((highest || 1) / step) * step };
	}

	/** Draw `rows` ({label, detail, and the figures of ranges.py}) into `element`; without a range it stays empty. */
	function render(element, rows) {
		rows = rows.filter((row) => row.hours_from != null);
		$(element).toggle(!!rows.length).empty();
		if (!rows.length) return;

		const { step, top } = scale(Math.max(...rows.map((row) => row.highest)));
		const at = (value) => `${(value / top) * 100}%`;
		const span = (name, from, to) => `<div class="${name}" style="left: ${at(from)}; width: ${at(to - from)}"></div>`;
		const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, index) => Number((index * step).toPrecision(6)));
		const grid = ticks.map((tick) => `<div class="ec-grid" style="left: ${at(tick)}"></div>`).join("");
		const facts = (row) => [
			[__("Optimistic"), row.hours_from],
			[__("Conservative"), row.hours_to],
			[__("Lowest Optimistic"), row.lowest],
			[__("Highest Conservative"), row.highest],
			[__("Overall Average"), row.average],
		];
		const key = (mark, label) => `<span><span class="ec-key">${mark}</span>${esc(label)}</span>`;

		$(element).html(`${STYLE}<div class="estimate-chart">
			<div class="ec-legend">
				${key(`<span class="ec-range" style="width: 100%"></span>`, __("Optimistic to conservative"))}
				${key(`<span class="ec-spread" style="width: 100%"></span>`, __("Lowest to highest estimate"))}
				${key(`<span class="ec-average" style="left: 50%; height: 12px"></span>`, __("Overall Average"))}
			</div>
			${rows
				.map(
					(row, index) => `<div class="ec-row" tabindex="0" role="img" data-index="${index}" aria-label="${esc(
						`${row.label}: ${facts(row).map(([label, value]) => `${label} ${number(value)}`).join(", ")}`
					)}">
						<div>${esc(row.label)}${row.detail ? `<div class="text-muted small">${esc(row.detail)}</div>` : ""}</div>
						<div class="ec-track">${grid}${span("ec-spread", row.lowest, row.highest)}${span("ec-range", row.hours_from, row.hours_to)}
							<div class="ec-average" style="left: ${at(row.average)}"></div></div>
						<div class="text-nowrap">${number(row.hours_from)} – ${number(row.hours_to)}</div>
					</div>`
				)
				.join("")}
			<div class="ec-row ec-axis"><div></div><div class="ec-track">${ticks
				.map((tick) => `<span style="left: ${at(tick)}">${number(tick)}</span>`)
				.join("")}</div><div class="text-right">${__("Hours")}</div></div>
			<div class="ec-tip" hidden></div>
		</div>`);

		const tip = element.querySelector(".ec-tip");
		const show = (event) => {
			const row = rows[event.currentTarget.dataset.index];
			tip.innerHTML = `<b>${esc(row.label)}</b><table>${facts(row)
				.map(([label, value]) => `<tr><td class="text-muted">${esc(label)}</td><td><b>${number(value)}</b></td></tr>`)
				.join("")}</table>`;
			tip.hidden = false;
			const box = event.currentTarget.getBoundingClientRect();
			const x = event.clientX || box.left + box.width / 2;
			const y = event.clientY || box.bottom;
			tip.style.left = `${Math.max(8, Math.min(x + 14, window.innerWidth - tip.offsetWidth - 8))}px`;
			tip.style.top = `${Math.max(8, Math.min(y + 14, window.innerHeight - tip.offsetHeight - 8))}px`;
		};
		$(element).find(".ec-row[tabindex]").on("pointermove focus", show).on("pointerleave blur", () => (tip.hidden = true));
	}

	window.phamos_estimate_chart = { render };
})();
