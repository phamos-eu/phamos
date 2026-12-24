// The ERP tabs of this site talk to each other (BroadcastChannel), so the floating bar can take a
// screenshot of the ERP tab the user is looking at with no permission at all: that tab draws itself,
// as Phriend's first screenshot is drawn, and sends the picture back. Another site (GitLab, …)
// is out of reach this way.
//
//   ask   the bar's tab, to every tab: "who is in front?"
//   claim a visible tab: "me", with when it was last focused
//   go    the bar's tab, to the chosen one: "draw yourself"
//   shot  that tab: the picture (a data URL) or what went wrong
//
// Outside Chrome the minimized report's bar sits in every ERP tab; those tabs and the report's
// own tab talk through post() and on() (flow.js: "report-…" messages).

const CHANNEL = "phriend:tabs";
const CLAIM_MS = 300; // how long the claims of the visible tabs are awaited
const SHOT_MS = 15000; // how long the chosen tab may take to draw itself

// The tab to capture among the claims: the one focused last. Null when no ERP tab is in front.
export function pick_tab(claims) {
	let best = null;
	for (const claim of claims || []) if (!best || claim.focused_at > best.focused_at) best = claim;
	return best ? best.tab : null;
}

export class TabBridge {
	// capture(): Promise of this page's screenshot as a data URL
	constructor(capture) {
		this.capture = capture;
		this.tab = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
		this.focused_at = document.visibilityState === "visible" ? Date.now() : 0;
		this.pending = new Map(); // request id → { claims, on_shot }
		this.listeners = new Map(); // message type → [callback]
		const seen = () => {
			if (document.visibilityState === "visible") this.focused_at = Date.now();
		};
		window.addEventListener("focus", seen);
		document.addEventListener("visibilitychange", seen);
		this.channel = typeof BroadcastChannel === "function" ? new BroadcastChannel(CHANNEL) : null;
		if (this.channel) this.channel.onmessage = (e) => this.receive(e.data || {});
	}

	visible() {
		return document.visibilityState === "visible";
	}

	receive(message) {
		const request = this.pending.get(message.id);
		if (message.type === "ask") {
			if (this.visible()) this.channel.postMessage({ type: "claim", id: message.id, tab: this.tab, focused_at: this.focused_at });
		} else if (message.type === "go") {
			if (message.tab !== this.tab) return;
			this.capture().then(
				(url) => this.channel.postMessage({ type: "shot", id: message.id, url }),
				(e) => this.channel.postMessage({ type: "shot", id: message.id, error: String((e && e.message) || e) })
			);
		} else if (message.type === "claim" && request) request.claims.push(message);
		else if (message.type === "shot" && request && request.on_shot) request.on_shot(message);
		else (this.listeners.get(message.type) || []).forEach((cb) => cb(message));
	}

	// To every other ERP tab of this site
	post(message) {
		if (this.channel) this.channel.postMessage(message);
	}

	// cb(message) for every message of this type from another tab
	on(type, cb) {
		if (!this.listeners.has(type)) this.listeners.set(type, []);
		this.listeners.get(type).push(cb);
	}

	// The screenshot of the ERP tab the user is looking at (this one or another), as a data URL;
	// null when the tab in front is not an ERP tab of this site.
	async capture_front() {
		const id = `${this.tab}-${Date.now().toString(36)}`;
		const request = { claims: [], on_shot: null };
		if (this.visible()) request.claims.push({ tab: this.tab, focused_at: this.focused_at });
		this.pending.set(id, request);
		try {
			if (this.channel) {
				this.channel.postMessage({ type: "ask", id });
				await new Promise((resolve) => setTimeout(resolve, CLAIM_MS));
			}
			const tab = pick_tab(request.claims);
			if (!tab) return null;
			if (tab === this.tab) return await this.capture();
			return await new Promise((resolve, reject) => {
				const timer = setTimeout(() => reject(new Error("The other tab did not answer")), SHOT_MS);
				request.on_shot = (shot) => {
					clearTimeout(timer);
					if (shot.url) resolve(shot.url);
					else reject(new Error(shot.error || "The other tab took no screenshot"));
				};
				this.channel.postMessage({ type: "go", id, tab });
			});
		} finally {
			this.pending.delete(id);
		}
	}
}
