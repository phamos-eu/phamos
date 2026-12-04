import { describe, expect, it } from "vitest"
import { statusModeIcons } from "./statusModes.js"

describe("statusModeIcons (#2292)", () => {
	it("Available: mic and camera on", () => expect(statusModeIcons("")).toEqual(["mic", "video"]))
	it("Be right back: joins muted", () => expect(statusModeIcons("brb")).toEqual(["mic-off", "video-off"]))
	it("Away: no calls", () => expect(statusModeIcons("away")).toEqual(["phone-off"]))
})
