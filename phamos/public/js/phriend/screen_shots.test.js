import { describe, expect, it } from "vitest";

import { find_flow_root, parse_data_url, shot_name } from "./screen_shots";

describe("parse_data_url", () => {
	it("reads the type and the bytes of a PNG data URL", () => {
		const parsed = parse_data_url("data:image/png;base64,AQID");
		expect(parsed.type).toBe("image/png");
		expect(Array.from(parsed.bytes)).toEqual([1, 2, 3]);
	});

	it("returns null for something that is not an image data URL", () => {
		expect(parse_data_url("not a url")).toBeNull();
		expect(parse_data_url("data:text/html;base64,AAAA")).toBeNull();
		expect(parse_data_url("")).toBeNull();
		expect(parse_data_url(undefined)).toBeNull();
	});
});

describe("shot_name", () => {
	it("ends in png for PNG and in jpg for other images", () => {
		expect(shot_name("image/png", 5)).toBe("screenshot-5.png");
		expect(shot_name("image/jpeg", 5)).toBe("screenshot-5.jpg");
	});
});

describe("find_flow_root", () => {
	it("returns the element whose shadow root holds the report panel", () => {
		const root = { querySelector: (selector) => (selector === ".panel" ? {} : null) };
		const other = { shadowRoot: { querySelector: () => null } };
		const host = { shadowRoot: root };
		const found = find_flow_root([{}, other, host]);
		expect(found.host).toBe(host);
		expect(found.root).toBe(root);
	});

	it("returns null when no report flow is open", () => {
		expect(find_flow_root([{}, { shadowRoot: { querySelector: () => null } }])).toBeNull();
		expect(find_flow_root([])).toBeNull();
	});
});
