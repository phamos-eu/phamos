// One-click step buttons under the Value Add number field of Desk forms and dialogs (Timesheet
// Record, Project Action Panel; #2407). Percent Billable has none (#2406). Loaded on demand:
//   frappe.require("timesheet_percent_steps.bundle.js").then(() => phamos.percent_steps.attach(field, set_value))
// The steps come from Phamos Settings; they only suggest values, any whole number 0–100 can be typed.
// The buttons are left out of the tab order: Tab goes from field to field, the number is typed.
import { STEPS_METHOD, normalizeSteps, parsePercent } from "./dev_action_panel/timesheetRating.js";

let steps_promise = null;

function get_steps() {
	if (!steps_promise) {
		steps_promise = frappe.xcall(STEPS_METHOD).then(normalizeSteps, () => {
			steps_promise = null;
			return normalizeSteps([]);
		});
	}
	return steps_promise;
}

function add_style() {
	if (document.getElementById("percent-steps-style")) return;
	const style = document.createElement("style");
	style.id = "percent-steps-style";
	style.textContent = `
		.percent-steps { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 6px; }
		.percent-steps .btn { min-width: 36px; font-variant-numeric: tabular-nums; }
	`;
	document.head.appendChild(style);
}

// `field`: a Frappe control (frm.fields_dict.x or dialog.fields_dict.x); `set_value(step)` sets it.
// Safe to call again on every form refresh: the buttons are built once per control.
function attach(field, set_value) {
	if (!field || !field.$wrapper) return Promise.resolve();
	// Kept on the control before the steps arrive, so two refreshes in a row build one group.
	if (!field.__percent_steps_promise) {
		field.__percent_steps_promise = get_steps().then((steps) => build(field, set_value, steps));
	} else {
		field.__percent_steps_promise.then((built) => built.mark(field.get_value()));
	}
	return field.__percent_steps_promise;
}

function build(field, set_value, steps) {
	add_style();

	const $group = $('<div class="percent-steps" role="group"></div>').attr("aria-label", __(field.df.label));
	const buttons = steps.map((step) =>
		$('<button type="button" tabindex="-1" class="btn btn-xs btn-default"></button>')
			.text(step)
			.attr("data-step", step)
			.on("click", () => {
				set_value(step);
				mark(step);
			})
			.appendTo($group)
	);
	field.$wrapper.find(".control-input-wrapper").first().after($group);

	function mark(value) {
		const current = parsePercent(value);
		for (const $button of buttons) {
			const active = Number($button.attr("data-step")) === current;
			$button.toggleClass("btn-primary", active).toggleClass("btn-default", !active).attr("aria-pressed", active);
		}
	}

	// Highlight follows typing and every value set from code (project preset, reload). Focus selects
	// the number, so typing replaces "100" instead of adding to it.
	if (field.$input) {
		field.$input.on("input change", () => mark(field.$input.val()));
		field.$input.on("focus", (event) => event.target.select());
	}
	const set_input = field.set_input.bind(field);
	field.set_input = (value, ...rest) => {
		const out = set_input(value, ...rest);
		mark(value);
		return out;
	};
	mark(field.get_value());

	return { mark, $group };
}

frappe.provide("phamos.percent_steps");
phamos.percent_steps.attach = attach;
phamos.percent_steps.get_steps = get_steps;
