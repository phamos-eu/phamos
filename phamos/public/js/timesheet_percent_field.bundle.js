// Value Add and Percent Billable in Desk forms and dialogs (Timesheet Record, Project Action Panel).
// Loaded on demand:
//   frappe.require("timesheet_percent_field.bundle.js").then(() => phamos.percent_field.attach(field, set_value, { buttons }))
// Puts "%" outside the number field, so nobody types it, and selects the number on focus, so typing
// "35" replaces it (#2406). With `buttons` (Value Add) it adds Less / More, 10 points per click.
// Percent Billable gets none: 100 is the norm, lowering it stays possible by typing. The buttons
// stay out of the tab order: Tab goes from field to field, the number is typed.
// They sit inside the control's input area, so Frappe hides them with it on a submitted record.
import { nudgePercent, parsePercent, PERCENT_NUDGE } from "./dev_action_panel/timesheetRating.js";

function add_style() {
	if (document.getElementById("percent-field-style")) return;
	const style = document.createElement("style");
	style.id = "percent-field-style";
	style.textContent = `
		.percent-field { display: flex; align-items: center; gap: 6px; }
		.percent-field > input.form-control { width: 6em; flex: none; text-align: right; font-variant-numeric: tabular-nums; }
		.percent-field__unit { color: var(--text-muted); }
		.percent-field__less { margin-left: 6px; }
	`;
	document.head.appendChild(style);
}

// `field`: a Frappe control (frm.fields_dict.x or dialog.fields_dict.x); `set_value(n)` sets it.
// Safe to call again on every form refresh: the control is set up once.
function attach(field, set_value, { buttons = true } = {}) {
	if (!field || !field.$input) return null;
	if (field.__percent_field) return field.__percent_field;
	add_style();

	const $area = field.$input.parent().addClass("percent-field");
	$('<span class="percent-field__unit" aria-hidden="true">%</span>').insertAfter(field.$input);
	field.$input.on("focus", (event) => event.target.select());

	const nudges = [];
	if (buttons) {
		for (const [direction, label] of [[-1, __("Less")], [1, __("More")]]) {
			nudges.push(
				$('<button type="button" tabindex="-1" class="btn btn-xs btn-default"></button>')
					.addClass(direction < 0 ? "percent-field__less" : "percent-field__more")
					.text(label)
					.attr("title", `${direction < 0 ? "−" : "+"}${PERCENT_NUDGE}`)
					.on("click", () => {
						const next = nudgePercent(field.get_value(), direction);
						set_value(next);
						mark(next);
					})
					.appendTo($area)
			);
		}
	}

	// Less is off at 0, More at 100; follows typing and every value set from code (project preset).
	function mark(value) {
		if (!nudges.length) return;
		const n = parsePercent(value);
		nudges[0].prop("disabled", n === 0);
		nudges[1].prop("disabled", n === 100);
	}
	field.$input.on("input change", () => mark(field.$input.val()));
	const set_input = field.set_input.bind(field);
	field.set_input = (value, ...rest) => {
		const out = set_input(value, ...rest);
		mark(value);
		return out;
	};
	mark(field.get_value());

	field.__percent_field = { mark };
	return field.__percent_field;
}

frappe.provide("phamos.percent_field");
phamos.percent_field.attach = attach;
