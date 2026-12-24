// Styles of the report flow, added to Phriend's Shadow DOM when the flow first opens.
// Colours come from the variables in ball.js, so light and dark follow the host.

export const FLOW_CSS = `
.overlay {
	position: fixed; inset: 0; display: flex; align-items: center; justify-content: center;
	padding: 24px; background: rgba(15, 15, 15, 0.45); animation: fade 0.14s ease-out;
}
.panel {
	/* one width for every step: a panel that changes size moves the buttons (UX review) */
	width: min(900px, 100%); max-height: calc(100vh - 48px); display: flex; flex-direction: column;
	background: var(--ph-bg); color: var(--ph-text); border: 1px solid var(--ph-border);
	border-radius: 14px; box-shadow: var(--ph-shadow); overflow: hidden; animation: rise 0.16s ease-out;
}
.pane[data-pane="2"] { max-width: 640px; } /* the text step reads better narrow */
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
header { display: flex; align-items: center; gap: 12px; padding: 14px 18px; border-bottom: 1px solid var(--ph-border); }
header svg.mini { width: 26px; height: 31px; flex: none; }
.heading { flex: 1; min-width: 0; }
.heading h2 { margin: 0; font-size: 16px; font-weight: 600; }
.heading p { margin: 0; font-size: 12px; color: var(--ph-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.dots { display: flex; gap: 0; }
/* a 24px target around a 9px dot */
.dot { position: relative; width: 24px; height: 24px; padding: 0; border: 0; border-radius: 50%; background: transparent; cursor: pointer; }
.dot::before { content: ""; position: absolute; left: 7.5px; top: 7.5px; width: 9px; height: 9px; border-radius: 50%; background: var(--ph-border-strong); }
.dot.on::before { background: var(--ph-accent); }
.dot:focus-visible, button:focus-visible, input:focus-visible, textarea:focus-visible, summary:focus-visible {
	outline: 2px solid var(--ph-focus); outline-offset: 2px;
}
.icon-btn { display: inline-flex; align-items: center; justify-content: center; width: 32px; height: 32px; padding: 0;
	border: 0; border-radius: 8px; background: transparent; color: var(--ph-muted); cursor: pointer; }
.icon-btn:hover { background: var(--ph-surface); color: var(--ph-text); }
main { flex: 1; min-height: 0; overflow: auto; padding: 18px; }
.pane[hidden] { display: none; }
footer { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 12px 18px; border-top: 1px solid var(--ph-border); }
footer .grow { flex: 1; }
footer .hint { font-size: 12px; color: var(--ph-muted); }
footer .shortcut-link { font-size: 12px; color: var(--ph-muted); text-decoration: underline dotted; text-underline-offset: 3px; }
footer .shortcut-link:hover { color: var(--ph-text); text-decoration-style: solid; }
button.btn { height: 34px; padding: 0 14px; border-radius: 8px; border: 1px solid var(--ph-border-strong);
	background: transparent; color: var(--ph-text); font: inherit; font-weight: 500; cursor: pointer; }
button.btn:hover { background: var(--ph-surface); }
button.btn.primary { background: var(--ph-accent); color: var(--ph-on-accent); border-color: var(--ph-accent); }
button.btn.primary:hover { opacity: 0.9; }
button.btn.ghost { border-color: transparent; color: var(--ph-muted); }
button.btn.ghost:hover { color: var(--ph-text); }
button.btn.danger { background: var(--ph-danger); border-color: var(--ph-danger); color: var(--ph-on-danger); }
button.btn[hidden] { display: none; }
button.btn.with-icon { display: inline-flex; align-items: center; gap: 6px; height: 32px; padding: 0 12px; font-size: 13px; }
button.btn.with-icon svg { flex: none; }
button.float-btn { height: 30px; margin-right: 4px; }
.field { display: block; font-size: 13px; color: var(--ph-muted); margin: 0 0 6px; }
input.input, textarea.input, select.input { width: 100%; padding: 9px 11px; border: 1px solid var(--ph-border-strong); border-radius: 8px;
	background: var(--ph-bg); color: var(--ph-text); font: inherit; font-size: 15px; outline: none; }
textarea.input { resize: vertical; min-height: 120px; line-height: 1.5; }
select.input { max-width: 320px; cursor: pointer; }
input.input:focus, textarea.input:focus, select.input:focus { border-color: var(--ph-focus); box-shadow: 0 0 0 2px var(--ph-focus); }
.input::placeholder { color: var(--ph-muted); opacity: 1; }
.gap { height: 16px; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; min-width: 120px; padding: 10px 14px;
	border: 1px solid var(--ph-border-strong); border-radius: 10px; background: transparent; color: var(--ph-text);
	font: inherit; text-align: left; cursor: pointer; }
.chip small { color: var(--ph-muted); font-size: 12px; }
.chip:hover { background: var(--ph-surface); }
.chip.on { background: var(--ph-chip); border-color: var(--ph-chip-border); color: var(--ph-chip-text); }
.chip.on small { color: var(--ph-chip-text); }
.chip.slim { min-width: 0; padding: 7px 16px; }
.reported { margin-top: 18px; padding-top: 14px; border-top: 1px solid var(--ph-border); min-height: 64px; }
.reported[hidden], .chip[hidden], [data-test-box][hidden], [data-priority-box][hidden] { display: none; }
[data-test-from] { margin-top: 6px; }
[data-test-from].warn { color: #c0392b; }
.reported-head { margin: 0 0 8px; font-size: 13px; color: var(--ph-muted); display: flex; align-items: baseline; gap: 6px; }
.reported-count { display: inline-block; min-width: 18px; padding: 0 6px; border-radius: 9px; background: var(--ph-surface);
	color: var(--ph-text); font-size: 12px; text-align: center; }
.reported-empty { margin: 0; font-size: 13px; color: var(--ph-muted); display: flex; align-items: baseline; gap: 6px; }
/* "See their status": where the reports here stand, in the Implementation Cockpit (#1671) */
.reported-cockpit { margin-left: auto; font-size: 13px; font-weight: 500; white-space: nowrap; }
/* a table in all but name: every row shares the columns (subgrid), so titles and the rest line
   up whatever the type's length */
.reported ul { list-style: none; margin: 0; padding: 0; display: grid; row-gap: 2px;
	grid-template-columns: max-content minmax(0, 1fr) minmax(0, max-content) max-content max-content; }
.reported li { grid-column: 1 / -1; display: grid; grid-template-columns: subgrid; }
.reported a { grid-column: 1 / -1; display: grid; grid-template-columns: subgrid; align-items: center; column-gap: 12px;
	padding: 6px 8px; border-radius: 8px; color: var(--ph-text); text-decoration: none; font-size: 13px; }
.reported a:hover { background: var(--ph-surface); }
.reported a:focus-visible { outline: 2px solid var(--ph-focus); outline-offset: 1px; }
.reported-type span { display: inline-block; padding: 1px 6px; border-radius: 6px; font-size: 11px;
	background: var(--ph-chip); color: var(--ph-chip-text); }
.reported-title { font-size: 14px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.reported-by { max-width: 11em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; color: var(--ph-muted); }
.reported-when, .reported-status { white-space: nowrap; color: var(--ph-muted); }
/* browsers without subgrid (before Chrome 117 / Safari 16): one wrapping line per report */
@supports not (grid-template-columns: subgrid) {
	.reported ul { display: block; }
	.reported li, .reported a { display: flex; flex-wrap: wrap; align-items: baseline; width: 100%; }
	.reported a { gap: 4px 12px; }
	.reported-title { flex: 1 1 200px; }
}
@media (max-width: 720px) {
	.reported ul { grid-template-columns: max-content minmax(0, 1fr) max-content; }
	.reported-by, .reported-status { display: none; }
}
.reported-all { margin: 6px 8px 0; font-size: 13px; color: var(--ph-muted); }
/* "Identify duplicates", on the Issue list: the button next to "See their status", and the groups it finds */
.reported-actions { margin-left: auto; display: flex; align-items: baseline; gap: 12px; }
.reported-actions .reported-cockpit { margin-left: 0; }
button.btn.small { height: 28px; padding: 0 10px; font-size: 13px; }
button.btn.red { background: var(--ph-red); border-color: var(--ph-red); color: #ffffff; font-weight: 600; }
button.btn.red:hover { background: #c41a22; border-color: #c41a22; }
.reported-empty.warn { color: var(--ph-danger); align-items: center; }
.dots[hidden], .dot[hidden] { display: none; }
.answers { margin: 0 0 16px; padding: 12px 14px; border: 1px solid var(--ph-border); border-radius: 8px; background: var(--ph-surface); }
.answers ul { margin: 0 0 8px; padding-left: 18px; font-size: 14px; line-height: 1.6; overflow-wrap: anywhere; }
.ask-head { display: flex; align-items: flex-start; gap: 8px; }
.ask-head .field { flex: 1; font-size: 15px; font-weight: 600; color: var(--ph-text); margin-bottom: 8px; }
.ask-remove { flex: none; width: 30px; height: 30px; margin: -5px 0 0; padding: 0; border: 1px solid var(--ph-border-strong); border-radius: 8px; background: var(--ph-bg); color: var(--ph-text); cursor: pointer; display: grid; place-items: center; }
.ask-remove:hover { background: var(--ph-surface); border-color: var(--ph-text); }
.chip.ask-not-relevant { border-style: dashed; color: var(--ph-muted); }
.ask-required { color: var(--ph-danger); }
.ask-q.missing { border-color: var(--ph-danger); }
.ask-missing { margin: 0 0 14px; font-size: 14px; color: var(--ph-danger); }
.ask-missing[hidden] { display: none; }
.ask-q { padding: 14px; border: 1px solid var(--ph-border); border-radius: 10px; }
button.btn.ask-other-btn { border: 1px solid var(--ph-chip-border); background: var(--ph-chip); color: var(--ph-chip-text); font-weight: 600; }
button.btn.ask-other-btn:hover { border-color: var(--ph-chip-text); }
.ask-other { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
.ask-other p { flex-basis: 100%; }
.ask-intro { margin: 0 0 14px; font-size: 14px; }
.ask-q { margin: 0 0 12px; }
.ask-q .chips:not(:empty) { margin: 0 0 8px; }
.dup-summary { margin: 0 0 12px; font-size: 13px; color: var(--ph-muted); }
.dup-group.reported { margin: 0 0 12px; padding: 8px; border: 1px solid var(--ph-border); border-radius: 10px; min-height: 0; }
.dup-head { margin: 0 8px 6px; display: flex; align-items: baseline; gap: 10px; font-size: 14px; }
.dup-kind { margin-left: auto; padding: 1px 8px; border: 1px solid currentColor; border-radius: 9px; font-size: 11px; white-space: nowrap; }
.dup-kind.same { color: var(--ph-success); }
.dup-kind.conflict { color: var(--ph-danger); }
.dup-why { margin: 6px 8px 2px; font-size: 13px; color: var(--ph-muted); }
/* a tick box in front of each row of a "Looks the same" group */
.dup-group.pickable ul { grid-template-columns: max-content max-content minmax(0, 1fr) minmax(0, max-content) max-content max-content; }
.dup-group.pickable a { grid-column: 2 / -1; }
.dup-pick { width: 16px; height: 16px; margin: 0 2px 0 8px; align-self: center; accent-color: var(--ph-focus); cursor: pointer; }
@media (max-width: 720px) {
	.dup-group.pickable ul { grid-template-columns: max-content max-content minmax(0, 1fr) max-content; }
}
.dup-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; margin: 8px 8px 2px; padding-top: 8px; border-top: 1px solid var(--ph-border); }
button.btn:disabled { opacity: 0.5; cursor: default; }
.dup-banner { margin: 0 0 12px; padding: 8px 12px; border-radius: 8px; background: var(--ph-surface); font-size: 13px; }
.dup-banner a { color: inherit; font-weight: 600; }
.dup-banner.warn, .hint.warn { color: var(--ph-danger); }
/* the merge screen */
.merge-opt { display: flex; gap: 10px; align-items: flex-start; padding: 10px 12px; margin: 0 0 8px;
	border: 1px solid var(--ph-border-strong); border-radius: 10px; cursor: pointer; }
.merge-opt.on { background: var(--ph-chip); border-color: var(--ph-chip-border); color: var(--ph-chip-text); }
.merge-opt input { margin-top: 3px; accent-color: var(--ph-focus); }
.merge-opt strong { display: block; font-size: 14px; }
.merge-opt small { font-size: 12px; color: var(--ph-muted); }
.merge-opt.on small { color: var(--ph-chip-text); }
.merge-field { margin: 0 0 12px 26px; width: calc(100% - 26px); font-size: 14px; }
.merge-field:disabled { opacity: 0.5; }
.merge-result { margin: 4px 0 0; padding: 8px 12px; border-radius: 8px; background: var(--ph-surface); font-size: 13px; color: var(--ph-muted); }
.shot { position: relative; }
.skeleton { display: flex; align-items: center; justify-content: center; gap: 10px; height: var(--ph-shot-h);
	border: 1px dashed var(--ph-border-strong); border-radius: 10px; color: var(--ph-muted);
	background: linear-gradient(100deg, var(--ph-surface) 40%, var(--ph-bg) 50%, var(--ph-surface) 60%) 0 0 / 200% 100%;
	animation: shimmer 1.2s linear infinite; }
.spinner { width: 16px; height: 16px; border: 2px solid var(--ph-border-strong); border-top-color: var(--ph-text);
	border-radius: 50%; animation: spin 0.8s linear infinite; }
.no-shot { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px; text-align: center;
	height: var(--ph-shot-h); border: 1px dashed var(--ph-border-strong); border-radius: 10px; color: var(--ph-muted); }
.shot-bar { display: flex; align-items: center; gap: 8px; margin-top: 10px; font-size: 13px; color: var(--ph-muted); }
.shot-bar .grow { flex: 1; }
.annotator { display: flex; gap: 10px; align-items: flex-start; }
.tools { display: flex; flex-direction: column; gap: 6px; }
.tool-gap { height: 6px; }
.tool { display: inline-flex; align-items: center; justify-content: center; width: 38px; height: 38px; padding: 0;
	border: 1px solid var(--ph-border-strong); border-radius: 8px; background: transparent; color: var(--ph-text); cursor: pointer; }
.tool:hover { background: var(--ph-surface); }
.tool.on { background: var(--ph-chip); border-color: var(--ph-chip-border); color: var(--ph-chip-text); }
/* Delete waits for a selected drawing */
.tool:disabled { opacity: 0.4; cursor: default; }
.tool:disabled:hover { background: transparent; }
/* the screenshot area keeps one height whether loading, failed or shown (UX review) */
.panel { --ph-shot-h: min(52vh, 460px); }
.annotator.off { opacity: 0.25; pointer-events: none; }
/* the row of images under the screenshot: the page screenshot, added images, "Upload image" */
.shot-strip { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-top: 10px; }
.strip-item { position: relative; }
button.strip-thumb { display: flex; align-items: center; justify-content: center; width: 72px; height: 48px; padding: 0; overflow: hidden;
	border: 2px solid var(--ph-border); border-radius: 8px; background: var(--ph-surface); color: var(--ph-muted); font: 11px var(--ph-font); cursor: pointer; }
button.strip-thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
button.strip-thumb.on { border-color: var(--ph-accent); }
button.strip-thumb.off img { opacity: 0.35; }
button.strip-remove { position: absolute; top: -7px; right: -7px; width: 20px; height: 20px; padding: 0; border-radius: 50%;
	border: 1px solid var(--ph-border-strong); background: var(--ph-bg); color: var(--ph-text); font: 14px/1 var(--ph-font); cursor: pointer; }
button.strip-remove:hover { background: var(--ph-danger); border-color: var(--ph-danger); color: var(--ph-on-danger); }
button.strip-add { display: inline-flex; flex-direction: column; align-items: center; justify-content: center; gap: 1px; width: 72px; height: 48px;
	padding: 0; border: 1px dashed var(--ph-border-strong); border-radius: 8px; background: transparent; color: var(--ph-muted);
	font: 11px var(--ph-font); cursor: pointer; }
button.strip-add span { font-size: 18px; line-height: 1; }
button.strip-add:hover { background: var(--ph-surface); color: var(--ph-text); }
/* "Add screenshot": solid and in the accent colour, so it doesn't read as "Upload image" */
/* one height and one line for every tile in the row, so they stand in a straight line */
button.strip-thumb, button.strip-add { box-sizing: border-box; flex: none; vertical-align: middle; }
button.strip-add { width: auto; min-width: 72px; padding: 0 12px; white-space: nowrap; }
.strip-item { display: inline-flex; }
button.strip-take { width: auto; padding: 0 12px; border: 1px solid var(--ph-accent); color: var(--ph-accent); font-weight: 600; }
button.strip-take:hover { background: var(--ph-accent); color: var(--ph-on-accent, #fff); }
.strip-note { font-size: 12px; color: var(--ph-muted); }
.pane.dropping .shots { outline: 2px dashed var(--ph-accent); outline-offset: 4px; border-radius: 10px; }
.thumbs { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; margin-top: 8px; }
.canvas-wrap { position: relative; flex: 1; min-width: 0; height: var(--ph-shot-h); overflow: auto; display: flex; align-items: center; justify-content: center;
	border: 1px solid var(--ph-border); border-radius: 10px; background: var(--ph-surface); }
.canvas-wrap canvas { display: block; max-width: 100%; max-height: 100%; width: auto; height: auto; cursor: crosshair; touch-action: none; }
.text-input { position: absolute; min-width: 180px; padding: 2px 6px; font: 600 18px/1.2 var(--ph-font); color: var(--ph-red);
	background: rgba(255, 255, 255, 0.95); border: 2px solid var(--ph-red); border-radius: 4px; outline: none; z-index: 1;
	transform: translate(-6px, -4px); resize: none; overflow: hidden; white-space: pre-wrap; overflow-wrap: anywhere; box-sizing: border-box; }
.summary { display: grid; grid-template-columns: minmax(0, 1fr) 220px; gap: 18px; align-items: start; }
.summary h3 { margin: 0 0 4px; font-size: 17px; font-weight: 600; }
.summary h3.built { color: var(--ph-muted); font-weight: 500; }
.meta { margin: 0 0 14px; font-size: 13px; color: var(--ph-muted); }
.comment { margin: 0 0 14px; white-space: pre-wrap; font-size: 14px; }
button.to-step { display: block; width: 100%; padding: 2px 4px; margin: 0 -4px; border: 0; border-radius: 6px; background: transparent;
	color: inherit; font: inherit; text-align: left; cursor: pointer; }
button.to-step:hover { background: var(--ph-surface); }
.thumb { width: 100%; border: 1px solid var(--ph-border); border-radius: 8px; display: block; }
.facts-title { margin: 0 0 4px; font-size: 12px; color: var(--ph-muted); }
.fact { display: flex; justify-content: space-between; gap: 16px; padding: 6px 0; border-top: 1px solid var(--ph-border); font-size: 13px; }
.fact span:first-child { color: var(--ph-muted); flex: none; }
.fact span:last-child { text-align: right; overflow-wrap: anywhere; }
details { margin-top: 10px; font-size: 13px; }
summary { cursor: pointer; color: var(--ph-muted); }
pre { max-height: 220px; overflow: auto; padding: 10px; border-radius: 8px; background: var(--ph-surface);
	font: 12px/1.45 ui-monospace, SFMono-Regular, Menlo, monospace; white-space: pre-wrap; overflow-wrap: anywhere; }
.confirm { font-size: 14px; }
@keyframes fade { from { opacity: 0; } }
@keyframes rise { from { opacity: 0; transform: translateY(8px) scale(0.99); } }
@keyframes shimmer { to { background-position: -200% 0; } }
@keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 720px) {
	.overlay { padding: 0; align-items: stretch; }
	.panel { max-height: 100vh; max-height: 100dvh; border-radius: 0; border: 0; }
	.annotator { flex-direction: column; }
	.tools { flex-direction: row; }
	.summary { grid-template-columns: 1fr; }
	footer .hint { display: none; }
}
@media (prefers-reduced-motion: reduce) {
	.overlay, .panel { animation: none; }
	.skeleton { animation: none; }
	.spinner { animation: none; }
}
`;
