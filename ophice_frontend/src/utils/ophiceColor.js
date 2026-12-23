// Every person's own ring colour in Ophice (#2053): shared with the cockpit chats.
export { ringHue } from "@spa/utils/channelChat.js"

/**
 * A chat tinted in the colour of its space (#2414): the same hue as the space on the map and the
 * meeting's frame (75% / 50%), laid thinly over the chat's own background, so it works in light
 * and dark mode. No hue: no tint.
 * @param {number | null | undefined} hue
 */
export function areaTint(hue) {
	if (hue === null || hue === undefined || !Number.isFinite(Number(hue))) return {}
	const h = Number(hue)
	return {
		backgroundImage: `linear-gradient(hsl(${h} 75% 50% / 0.12), hsl(${h} 75% 50% / 0.12))`,
		borderColor: `hsl(${h} 75% 50% / 0.6)`,
	}
}
