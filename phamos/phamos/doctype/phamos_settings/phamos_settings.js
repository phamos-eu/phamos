// Copyright (c) 2023, phamos.eu and contributors
// For license information, please see license.txt

frappe.ui.form.on('phamos Settings', {
    setup(frm) {
        // Party Accounts (#1529): a parent must be a group of the row's company with the right root type.
        const parent_account_query = (root_type) => (doc, cdt, cdn) => {
            const row = locals[cdt][cdn];
            return {
                filters: {
                    company: row.company,
                    is_group: 1,
                    root_type: root_type,
                },
            };
        };
        frm.set_query("debtor_parent_account", "party_account_settings", parent_account_query("Asset"));
        frm.set_query("creditor_parent_account", "party_account_settings", parent_account_query("Liability"));
    },
    validate: function(frm) {
        // Filter out the enabled channels
        let enabled_channels = (frm.doc.mattermost_channel || []).filter(
            (channel) => channel.enable
        );

        // Check if more than one channel is enabled
        if (enabled_channels.length > 1) {
            frappe.msgprint(__('Only one Mattermost Channel can be enabled at a time.'));
            // Prevent the form from being saved
            frappe.validated = false;
        }

        if (frm.doc.enable_raven_daily_thread && (!frm.doc.raven_bot || !frm.doc.raven_channel)) {
            frappe.msgprint(__('Raven Bot and Target channel are required when the Raven scheduler is enabled.'));
            frappe.validated = false;
        }
    },
    onload: function(frm) {
		// Set year options dynamically: last year, current year, next 2 years
		const currentYear = new Date().getFullYear();
		const years = [
			currentYear - 1,
			currentYear,
			currentYear + 1,
			currentYear + 2
		];
		frm.set_df_property('year', 'options', years.join('\n'));
	},
	refresh: function (frm) {
		const d = new Date();
		const months = [
			"January",
			"February",
			"March",
			"April",
			"May",
			"June",
			"July",
			"August",
			"September",
			"October",
			"November",
			"December",
		];
		const yStr = String(d.getFullYear());
		const curMonth = months[d.getMonth()];
		// Single DocType: is_new() is never true — default only when fields are empty.
		if (!frm.doc.month) {
			frm.set_value("month", curMonth);
		}
		if (!frm.doc.year) {
			frm.set_value("year", yStr);
		} else if (typeof frm.doc.year === "number") {
			frm.set_value("year", String(frm.doc.year));
		}
	},
	update_activity_costs: function (frm) {
		// Activity Cost from the Employment Contract (#2411). The server reads the saved settings.
		if (frm.is_dirty()) {
			frappe.msgprint(__("Please save the settings first."));
			return;
		}
		frappe.call({
			method: "phamos.phamos.activity_cost.update_activity_costs",
			type: "POST",
			freeze: true,
			freeze_message: __("Updating Activity Costs..."),
			callback(r) {
				if (r.exc || !r.message) {
					return;
				}
				const m = r.message;
				if (m.error) {
					frappe.msgprint({ title: __("Activity Costs"), message: m.error, indicator: "orange" });
					return;
				}
				const esc = frappe.utils.escape_html;
				const lines = [
					__("Activity Type: {0}", [esc(m.activity_type)]),
					__("Created: {0}", [m.created]),
					__("Updated: {0}", [m.updated]),
					__("Unchanged: {0}", [m.unchanged]),
					__("Set to 0 (no contract applies today): {0}", [m.cleared]),
					__("Skipped: {0}", [m.skipped.length]),
				];
				let skipped = "";
				if (m.skipped.length) {
					skipped =
						"<ul>" +
						m.skipped
							.map((s) => `<li>${esc(s.employee)} ${esc(s.employee_name || "")}: ${esc(s.reason)}</li>`)
							.join("") +
						"</ul>";
				}
				frappe.msgprint({
					title: __("Activity Costs"),
					message: lines.join("<br>") + skipped,
					indicator: m.skipped.length ? "orange" : "green",
				});
			},
		});
	},
	execute_scheduled_job: function (frm) {
		if (!frm.doc.month || !frm.doc.year) {
			frappe.msgprint(__("Please select Month and Year"));
			return;
		}
		frappe.confirm(
			__(
				"Create Monthly Implementation Summaries for open Implementations that have timesheets in {0} {1}?",
				[frm.doc.month, frm.doc.year]
			),
			() => {
				frappe.call({
					method:
						"phamos.phamos.doctype.monthly_implementation_summary.create_monthly_implementation_summaries.run_manual_mis_creation",
					args: {
						month: frm.doc.month,
						year: String(frm.doc.year),
					},
					freeze: true,
					freeze_message: __("Creating Monthly Implementation Summaries..."),
					callback: function (r) {
						if (r.exc) {
							return;
						}
						const m = r.message || {};
						let detailBlock = "";
						if (m.details && m.details.length) {
							const esc =
								frappe.utils && frappe.utils.escape_html
									? frappe.utils.escape_html
									: function (t) {
											const h = document.createElement("div");
											h.textContent = t == null ? "" : String(t);
											return h.innerHTML;
									  };
							const chunks = m.details.map(function (d) {
								const lines = [];
								if (d.implementation) {
									lines.push(
										"<strong>" +
											esc(__("Implementation")) +
											":</strong> " +
											esc(d.implementation)
									);
								}
								if (d.why_skipped) {
									lines.push(esc(d.why_skipped));
								}
								if (d.blocking_mis && d.blocking_mis.length) {
									const blk = d.blocking_mis
										.map(function (b) {
											return (
												esc(b.name) +
												" (" +
												esc(b.status != null ? b.status : b.docstatus) +
												")"
											);
										})
										.join(", ");
									lines.push(
										"<strong>" +
											esc(__("Blocking MIS")) +
											":</strong> " +
											blk
									);
								}
								if (!lines.length) {
									lines.push(esc(JSON.stringify(d)));
								}
								return '<div style="margin-bottom:12px">' + lines.join("<br>") + "</div>";
							});
							detailBlock =
								"<br><br><strong>" +
								__("Why implementations were skipped (if any)") +
								"</strong>" +
								'<div style="font-size:13px;max-height:320px;overflow:auto;margin-top:8px">' +
								chunks.join("") +
								"</div>";
						}
						frappe.msgprint({
							title: __("Job finished"),
							message: __(
								"Created: {0}<br>Skipped (already exists): {1}<br>Skipped (no timesheets in period): {2}<br>Errors: {3}<br><br>Server log: <code>logs/phamos.mis_creation.log</code> (under your site folder)",
								[
									m.created || 0,
									m.skipped_existing || 0,
									m.skipped_no_timesheets || 0,
									m.errors || 0,
								]
							) + detailBlock,
							indicator: m.errors ? "red" : "green",
						});
					},
				});
			}
		);
	},
	execute_raven_thread: function (frm) {
		if (!frm.doc.raven_bot || !frm.doc.raven_channel) {
			frappe.msgprint(__("Please set Raven Bot and Target channel first."));
			return;
		}
		frappe.confirm(
			__("Post a test daily thread to Raven now?"),
			() => {
				frappe.call({
					method: "phamos.custom_scripts.custom_python.raven_daily_thread.test_raven_thread",
					freeze: true,
					freeze_message: __("Posting to Raven..."),
					callback: function (r) {
						if (r.exc) {
							return;
						}
						frappe.msgprint({
							title: __("Success"),
							message: __("Daily thread posted to Raven."),
							indicator: "green",
						});
						frm.reload_doc();
					},
				});
			}
		);
	},
});
