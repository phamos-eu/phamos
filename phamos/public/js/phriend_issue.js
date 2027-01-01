// Phriend buttons on Issue: jump back to the reported page; any Issue can get GitLab issues,
// several if needed, listed in the "GitLab Issues" block (GitLab Issue records linked to it).

frappe.ui.form.on("Issue", {
	phriend_screenshot(frm) {
		phriend_render_preview(frm);
	},

	refresh(frm) {
		if (frm.is_new()) return;

		if (frm.doc.phriend_type) {
			phriend_render_preview(frm);
			if (frm.doc.phriend_page_url) {
				frm.add_custom_button(
					__("Open Reported Page"),
					() => window.open(frm.doc.phriend_page_url, "_blank"),
					__("Phriend")
				);
			}
		}

		// Where this report stands, in the Implementation Cockpit (#1671): only with an implementation
		// and for users who may open the cockpit (frappe.boot.phriend.implementation_cockpit).
		if (frm.doc.custom_implementation && frappe.boot.phriend && frappe.boot.phriend.implementation_cockpit) {
			frm.add_custom_button(__("Status in the Implementation Cockpit"), () =>
				window.open(`/implementation-cockpit/status?issue=${encodeURIComponent(frm.doc.name)}`, "_blank", "noopener")
			);
		}

		// once it has one, the highlighted button opens it; another can still be created beside it (#2258)
		if (frm.doc.gitlab_issue_url) {
			frm.add_custom_button(__("Open GitLab Issue"), () =>
				window.open(frm.doc.gitlab_issue_url, "_blank", "noopener")
			).addClass("btn-primary");
			frm.add_custom_button(__("Create another GitLab Issue"), () => phriend_create_gitlab_issue(frm));
		} else {
			frm.add_custom_button(__("Create GitLab Issue"), () => phriend_create_gitlab_issue(frm)).addClass("btn-primary");
		}
		phriend_render_gitlab_issues(frm);
	},
});

function phriend_render_gitlab_issues(frm) {
	const field = frm.get_field("phriend_gitlab_issues");
	if (!field || !frm.doc.gitlab_issue_url) return;
	const esc = frappe.utils.escape_html;
	const label = `<label class="control-label">${esc(__("GitLab Issues"))}</label>`;
	frappe.call("phamos.phriend.gitlab_issues.get_issue_gitlab", { issue: frm.doc.name }).then(({ message }) => {
		const rows = message || [];
		if (!rows.length) {
			field.$wrapper.html(
				`<div class="form-group">${label}<p class="text-muted small">${esc(
					__("Not linked as a record in ERPNext.")
				)} <a href="${encodeURI(frm.doc.gitlab_issue_url)}" target="_blank" rel="noopener">${esc(
					__("Open in GitLab")
				)}</a></p></div>`
			);
			return;
		}
		const items = rows
			.map((row) => {
				const closed = row.state === "closed";
				const state = `<span class="indicator-pill ${closed ? "gray" : "green"}">${esc(
					closed ? __("Closed") : __("Open")
				)}</span>`;
				const labels = row.labels
					.map((l) => `<span class="badge badge-light text-muted" style="font-weight: normal;">${esc(l)}</span>`)
					.join(" ");
				return `<li style="margin-bottom: var(--margin-sm);">
					<a href="${encodeURI(row.url)}" target="_blank" rel="noopener"><b>${esc(row.reference)}</b> ${esc(
					row.title
				)}</a>
					<div class="small" style="margin-top: 2px;">${state} ${labels}</div>
				</li>`;
			})
			.join("");
		field.$wrapper.html(
			`<div class="form-group">${label}<ul class="list-unstyled" style="margin: 0;">${items}</ul></div>`
		);
	});
}

// The images the reporter added besides the screenshot: attachments named
// phriend-<issue>-<n>.<ext> (api._save_file), in their order
function phriend_added_images(frm) {
	const prefix = `phriend-${frm.doc.name}-`;
	const number = (f) => parseInt(f.file_name.slice(prefix.length), 10);
	return ((frm.get_docinfo() || {}).attachments || [])
		.filter((f) => f.file_name && f.file_name.startsWith(prefix) && number(f) > 0)
		.sort((a, b) => number(a) - number(b))
		.map((f) => f.file_url);
}

// One image large, the others small below it: a click on one shows it large. The link under
// the large one is its file; the Attach field (only ever the screenshot) stays hidden.
function phriend_render_preview(frm) {
	const field = frm.get_field("phriend_screenshot_preview");
	if (!field) return;
	frm.toggle_display("phriend_screenshot", false);
	const esc = frappe.utils.escape_html;
	const shown = [];
	if (frm.doc.phriend_screenshot) shown.push({ url: frm.doc.phriend_screenshot, label: __("Screenshot") });
	phriend_added_images(frm).forEach((url, n) => shown.push({ url, label: __("Image {0}", [n + 1]) }));
	const label = `<label class="control-label">${__("Screenshot")}</label>`;
	if (!shown.length) {
		field.$wrapper.html(
			`<div class="form-group">${label}<p class="text-muted small">${__("No screenshot was captured for this report.")}</p></div>`
		);
		return;
	}
	const border = "border: 1px solid var(--border-color); border-radius: var(--border-radius-md);";
	const thumbs =
		shown.length > 1
			? `<div style="display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px;">${shown
					.map(
						(s, i) => `<button type="button" class="btn p-0" data-phriend-shot="${i}" title="${esc(s.label)}"
							style="width: 72px; height: 48px; overflow: hidden; ${border}">
							<img src="${encodeURI(s.url)}" alt="${esc(s.label)}" style="width: 100%; height: 100%; object-fit: cover;">
						</button>`
					)
					.join("")}</div>`
			: "";
	field.$wrapper.html(
		`<div class="form-group">${label}
			<a data-phriend-big target="_blank" title="${__("Open full size")}"><img style="max-width: 100%; ${border}"></a>
			${thumbs}
			<a data-phriend-url target="_blank" class="small text-muted d-inline-block mt-2" style="word-break: break-all;"></a>
		</div>`
	);
	const show = (i) => {
		const { url, label } = shown[i];
		const href = encodeURI(url);
		field.$wrapper.find("[data-phriend-big]").attr("href", href).find("img").attr({ src: href, alt: label });
		field.$wrapper.find("[data-phriend-url]").attr("href", href).text(url);
		field.$wrapper.find("[data-phriend-shot]").each((n, b) => {
			b.style.borderColor = n === i ? "var(--primary)" : "var(--border-color)";
			b.setAttribute("aria-pressed", String(n === i));
		});
	};
	field.$wrapper.find("[data-phriend-shot]").on("click", (e) => show(Number(e.currentTarget.dataset.phriendShot)));
	show(0);
}

function phriend_create_gitlab_issue(frm) {
	if (frm.is_dirty()) {
		// the GitLab project comes from the saved Implementation (#2167)
		frappe.msgprint(__("Save the Issue first."));
		return;
	}
	const esc = frappe.utils.escape_html;
	frappe.call("phamos.phriend.api.get_gitlab_defaults", { issue: frm.doc.name }).then(({ message: defaults }) => {
		// no Implementation, or no GitLab Project for it: no GitLab issue (#2167)
		if (!defaults.implementation) {
			frappe.msgprint({
				title: __("No Implementation"),
				indicator: "orange",
				message: __("Set the Implementation on this Issue first. The GitLab project is taken from it."),
			});
			return;
		}
		const projects = defaults.gitlab_projects || [];
		if (!projects.length) {
			frappe.msgprint({
				title: __("No GitLab Project"),
				indicator: "orange",
				message: frappe.model.can_write("GitLab Project")
					? __("No GitLab Project is linked to Implementation {0}. Link one in {1} first.", [
							esc(defaults.implementation),
							`<a href="/app/gitlab-project">${__("GitLab Project")}</a>`,
					  ])
					: __("No GitLab Project is linked to Implementation {0}. Ask a System Manager to link one.", [
							esc(defaults.implementation),
					  ]),
			});
			return;
		}
		if (!defaults.has_token) {
			frappe.msgprint({
				title: __("GitLab not set up"),
				indicator: "orange",
				message: __("Add a GitLab token in {0} or {1} first.", [
					`<a href="/app/phriend-settings">${__("Phriend Settings")}</a>`,
					`<a href="/app/gitlab-settings">${__("GitLab Settings")}</a>`,
				]),
			});
			return;
		}

		// a Phriend report without a "Validation" (questions skipped): its questions must be answered here
		frappe.call({
			method: "phamos.phriend.api.get_validation_questions",
			args: { issue: frm.doc.name },
			freeze: true,
			freeze_message: __("Preparing the validation questions..."),
		}).then(({ message }) => phriend_gitlab_dialog(frm, defaults, projects, (message && message.questions) || []));
	});
}

function phriend_gitlab_dialog(frm, defaults, projects, questions) {
	const esc = frappe.utils.escape_html;
	const validation_fields = questions.length
		? [
				{ fieldtype: "Section Break", label: __("Validation") },
				{
					fieldtype: "HTML",
					fieldname: "validation_intro",
					options: `<p class="text-muted small">${esc(
						__("Required: the answers become the Validation of the Issue and the GitLab issue.")
					)}</p>`,
				},
				...questions.map((q, i) => ({
					fieldtype: "Data",
					fieldname: `validation_${i}`,
					label: q.text,
					reqd: 1,
					description: q.options.length ? __("For example: {0}", [q.options.join(" · ")]) : "",
				})),
				{ fieldtype: "Section Break" },
		  ]
		: [];
	let project_labels = []; // [{name, color, text_color}] of the chosen GitLab project
	const dialog = new frappe.ui.Dialog({
		title: __("Create GitLab Issue"),
		fields: [
			{
				fieldtype: "Data",
				fieldname: "title",
				label: __("Issue Title"),
				reqd: 1,
				default: frm.doc.subject,
			},
			...validation_fields,
			projects.length > 1
				? {
						fieldtype: "Select",
						fieldname: "gitlab_project",
						label: __("GitLab Project"),
						reqd: 1,
						options: [{ label: "", value: "" }].concat(
							projects.map((p) => ({ label: p.label, value: p.name }))
						),
				  }
				: {
						fieldtype: "HTML",
						fieldname: "where",
						options: `<p class="text-muted small">${__("Will be created in {0}", [
							`<b>${esc(projects[0].label)}</b>`,
						])}</p>`,
				  },
			{
				fieldtype: "MultiSelectPills",
				fieldname: "labels",
				label: __("Labels"),
				description: __("Only labels from GitLab Labels"),
				get_data: (txt) => {
					const search = (txt || "").toLowerCase();
					return project_labels
						.filter((l) => l.name.toLowerCase().includes(search))
						.map((l) => ({ label: l.name, value: l.name }));
				},
			},
			{
				fieldtype: "Select",
				fieldname: "milestone",
				label: __("Milestone"),
				options: [{ label: "", value: "" }],
			},
		],
		primary_action_label: __("Create Issue"),
		primary_action(values) {
			dialog.disable_primary_action();
			frappe.call({
				method: "phamos.phriend.api.create_gitlab_issue",
				args: {
					issue: frm.doc.name,
					title: values.title,
					labels: (values.labels || []).join(","),
					gitlab_project: values.gitlab_project || projects[0].name,
					milestone: values.milestone || "",
					validation: JSON.stringify(questions.map((q, i) => ({ q: q.text, a: values[`validation_${i}`] }))),
				},
				freeze: true,
				freeze_message: __("Sending to GitLab..."),
				callback(r) {
					if (!r.message) return;
					dialog.hide();
					frappe.show_alert(
						{
							message: __("GitLab issue {0} created", [r.message.reference || `#${r.message.iid}`]),
							indicator: "green",
						},
						6
					);
					if (!r.message.gitlab_issue) {
						frappe.msgprint({
							title: __("GitLab issue not linked"),
							indicator: "orange",
							message: __(
								"The GitLab issue was created, but it is not linked to this Issue. Usually its project is not in ERPNext yet: run Sync Projects in {0} before the next one. Otherwise see the {1}.",
								[
									`<a href="/app/gitlab-settings">${__("GitLab Settings")}</a>`,
									`<a href="/app/error-log">${__("Error Log")}</a>`,
								]
							),
						});
					}
					frm.reload_doc();
				},
				always: () => dialog.enable_primary_action(),
			});
		},
	});

	// pills in the colour of the GitLab Label
	const labels_field = dialog.get_field("labels");
	labels_field.get_pill_html = (value) => {
		const label = project_labels.find((l) => l.name === value);
		const style = label ? `background: ${esc(label.color)}; color: ${esc(label.text_color)};` : "";
		return `<button class="data-pill btn tb-selected-value" data-value="${encodeURIComponent(value)}" style="${style}">
			<span class="btn-link-to-form" style="${style}">${esc(value)}</span>
			<span class="btn-remove">${frappe.utils.icon("close")}</span>
		</button>`;
	};

	// labels and milestones of the chosen project; the default labels in the project's spelling
	const load_project_options = (gitlab_project) => {
		project_labels = [];
		dialog.set_df_property("milestone", "options", [{ label: "", value: "" }]);
		dialog.set_value("labels", []);
		if (!gitlab_project) return;
		frappe
			.call("phamos.phriend.api.get_gitlab_project_options", { issue: frm.doc.name, gitlab_project })
			.then(({ message }) => {
				project_labels = message.labels || [];
				// an exact spelling first, else the GitLab Label that differs only in case
				const names = new Set(project_labels.map((l) => l.name));
				const by_key = {};
				project_labels.forEach((l) => (by_key[l.name.trim().toLowerCase()] ??= l.name));
				const preset = (defaults.gitlab_labels || "")
					.split(",")
					.map((n) => (names.has(n.trim()) ? n.trim() : by_key[n.trim().toLowerCase()]))
					.filter(Boolean);
				dialog.set_value("labels", [...new Set(preset)]);
				dialog.set_df_property(
					"milestone",
					"options",
					[{ label: "", value: "" }].concat(
						(message.milestones || []).map((m) => ({
							label: m.due_date ? `${m.title} (${frappe.datetime.str_to_user(m.due_date)})` : m.title,
							value: String(m.id),
						}))
					)
				);
			});
	};
	if (projects.length > 1) {
		dialog.fields_dict.gitlab_project.df.onchange = () =>
			load_project_options(dialog.get_value("gitlab_project"));
	} else {
		load_project_options(projects[0].name);
	}
	dialog.show();
}
