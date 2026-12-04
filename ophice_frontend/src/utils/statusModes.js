/**
 * What being approached means in each status (#2292): small icons shown on the status buttons.
 * Available: mic and camera on right away. Be right back: approachable, joins muted. Away: no calls.
 * @param {string} kind  "" (Available), "brb" or "away"
 * @returns {string[]} Feather icon names
 */
export function statusModeIcons(kind) {
	if (kind === "away") return ["phone-off"]
	if (kind === "brb") return ["mic-off", "video-off"]
	return ["mic", "video"]
}
