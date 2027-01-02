import { describe, expect, it } from "vitest"

import { used_font_rules, with_font_inside } from "./page_fonts"

const rule = (family, weight, src) => ({
	cssText: `@font-face { font-family: ${family}; font-weight: ${weight}; src: ${src}; }`,
	style: { getPropertyValue: (name) => ({ "font-family": family, "font-weight": weight })[name] || "" },
})

describe("the page's fonts for the screenshot", () => {
	const inter = rule('"Inter"', "100 900", 'url("../fonts/Inter.woff2?v=3") format("woff2")')
	const faces = [
		{ family: "Inter", style: "normal", weight: "100 900", status: "loaded" },
		{ family: "Other", style: "normal", weight: "400", status: "unloaded" },
	]

	it("takes only the fonts the page has loaded, with the full address", () => {
		const sheets = [
			{ href: "http://site/assets/css/main.css", cssRules: [inter, rule("Other", "400", "url(other.woff2)"), { cssText: "a { color: red }" }] },
		]
		expect(used_font_rules(sheets, faces, "http://site/")).toEqual([
			{ text: inter.cssText, url: "http://site/assets/fonts/Inter.woff2?v=3" },
		])
	})

	it("passes over a stylesheet it may not read", () => {
		const foreign = {
			get cssRules() {
				throw new Error("SecurityError")
			},
		}
		expect(used_font_rules([foreign], faces, "http://site/")).toEqual([])
	})

	it("puts the font file into the rule", () => {
		const css = with_font_inside(inter.cssText, "data:font/woff2;base64,AA$&==")
		expect(css).toContain('src: url("data:font/woff2;base64,AA$&==")')
		expect(css).toContain("font-weight: 100 900")
		expect(css).not.toContain("Inter.woff2")
	})
})
