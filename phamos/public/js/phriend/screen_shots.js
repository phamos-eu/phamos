// More screenshots for the report flow: the reporter hides the flow, goes to another page or
// record, and takes a screenshot there. The flow is hidden while the shot is taken, so Phriend
// is not in it. The new image is handed to the flow like a file the reporter added.

const DATA_URL = /^data:(image\/[\w.+-]+);base64,([A-Za-z0-9+/=]+)$/;

// "data:image/png;base64,..." -> { type, bytes }, or null when it is not an image data URL
export function parse_data_url(url) {
	const match = DATA_URL.exec(url || "");
	if (!match) return null;
	const binary = atob(match[2]);
	const bytes = new Uint8Array(binary.length);
	for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
	return { type: match[1], bytes };
}

export function shot_name(type, stamp) {
	return `screenshot-${stamp}.${type === "image/png" ? "png" : "jpg"}`;
}

// the element that holds the open report flow (it has the .panel in its shadow root)
export function find_flow_root(elements) {
	for (const host of elements) {
		const root = host.shadowRoot;
		if (root && root.querySelector(".panel")) return { host, root };
	}
	return null;
}

const next_frame = () => new Promise((resolve) => requestAnimationFrame(() => resolve()));

async function grab() {
	const { capture, to_data_url } = await import("./capture");
	const shot = await capture();
	return typeof shot === "string" ? shot : to_data_url(shot);
}

export class ScreenShots {
	constructor(flow) {
		this.flow = flow;
		this.busy = false;
		this.bar = null;
		this.timer = setInterval(() => this.offer(), 300);
	}

	destroy() {
		clearInterval(this.timer);
		this.remove_bar();
	}

	__(text) {
		return this.flow.__ ? this.flow.__(text) : text;
	}

	find() {
		return find_flow_root([...document.body.children, ...document.documentElement.children]);
	}

	// put the button in the row of thumbnails; the flow redraws that row, so check again and again
	offer() {
		const found = this.find();
		const strip = found && found.root.querySelector(".shot-strip");
		if (!strip || strip.querySelector(".strip-screen")) return;
		const button = document.createElement("button");
		button.type = "button";
		button.className = "strip-add strip-screen";
		const plus = document.createElement("span");
		plus.textContent = "+";
		button.append(plus, this.__("Screenshot"));
		button.addEventListener("click", () => this.take());
		strip.append(button);
	}

	async take() {
		const found = this.find();
		if (this.busy || !found) return;
		this.busy = true;
		const shown = found.host.style.display;
		found.host.style.display = "none";
		try {
			if (await this.ask()) {
				await next_frame();
				await next_frame();
				this.add(found.root, await grab());
			}
		} catch (e) {
			this.remove_bar();
			window.alert(this.__("The screenshot could not be taken."));
		} finally {
			found.host.style.display = shown;
			this.busy = false;
		}
	}

	// a small bar over the page: true when the reporter takes the screenshot, false on cancel
	ask() {
		return new Promise((resolve) => {
			const bar = document.createElement("div");
			bar.style.cssText =
				"position:fixed;left:50%;bottom:20px;transform:translateX(-50%);z-index:2147483647;display:flex;gap:8px;" +
				"padding:8px 10px;border-radius:10px;background:#1f2937;color:#fff;font:13px sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.3)";
			const label = document.createElement("span");
			label.textContent = this.__("Go to the page you want, then take the screenshot.");
			label.style.alignSelf = "center";
			const finish = (value) => {
				document.removeEventListener("keydown", on_key, true);
				this.remove_bar();
				resolve(value);
			};
			const on_key = (event) => {
				if (event.key === "Escape") finish(false);
			};
			const make = (text, value) => {
				const button = document.createElement("button");
				button.type = "button";
				button.textContent = this.__(text);
				button.style.cssText = "padding:4px 10px;border:0;border-radius:6px;cursor:pointer;font:13px sans-serif";
				button.addEventListener("click", () => finish(value));
				return button;
			};
			bar.append(label, make("Take screenshot", true), make("Cancel", false));
			document.addEventListener("keydown", on_key, true);
			document.body.append(bar);
			this.bar = bar;
		});
	}

	remove_bar() {
		if (this.bar) this.bar.remove();
		this.bar = null;
	}

	// hand the image to the flow the way a chosen file arrives
	add(root, url) {
		const parsed = parse_data_url(url);
		if (!parsed) throw new Error("not an image");
		const file = new File([parsed.bytes], shot_name(parsed.type, Date.now()), { type: parsed.type });
		const transfer = new DataTransfer();
		transfer.items.add(file);
		const input = root.querySelector('input[type="file"]');
		if (input) {
			input.files = transfer.files;
			input.dispatchEvent(new Event("change", { bubbles: true }));
			return;
		}
		const pane = root.querySelector(".pane");
		if (pane) {
			pane.dispatchEvent(new DragEvent("drop", { dataTransfer: transfer, bubbles: true, cancelable: true, composed: true }));
		}
	}
}
