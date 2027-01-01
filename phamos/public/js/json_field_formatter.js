// JSON fields that are read-only or hidden show their text, never HTML (#2561).
//
// Frappe 15 has no formatter for the field type JSON, so a form put the value into the page as HTML. Some of our
// JSON fields hold text from outside (the configurator's answers, analyses of e-mails). Code escapes its value.
// A formatter that Frappe adds later wins.
frappe.provide("frappe.form.formatters");
frappe.form.formatters.JSON = frappe.form.formatters.JSON || ((...args) => frappe.form.formatters.Code(...args));
