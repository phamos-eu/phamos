// Geometry and figures of a chapter's burn-up chart (#2554), without Vue or the DOM.
import dayjs from "dayjs"

/** Short histories still get this many days, so a chapter of yesterday is no vertical line. */
const MIN_DAYS = 14

/** Clean axis steps (1, 2, 5, 10, 20, …) from 0 up to the first one at or above `max`, five at most. */
export function countTicks(max) {
	const top = Math.max(1, max)
	let step = 1
	for (let i = 0; top / step > 4; i++) step = [1, 2, 5][(i + 1) % 3] * 10 ** Math.floor((i + 1) / 3)
	return Array.from({ length: Math.ceil(top / step) + 1 }, (_, i) => i * step)
}

/** The last state on or before `date`; zero before the first. Points are in order of their date. */
export function stateOn(points, date) {
	return points.findLast((p) => p.date <= date) || { total: 0, closed: 0 }
}

/**
 * Everything the SVG needs. Both lines are steps: a count stays until the day it changes.
 * `box`: { width, height, left, right, top, bottom }, the last four the margins around the plot.
 */
export function burnUpChart({ points, today, since }, box) {
	const end = dayjs(today)
	const earliest = [points[0]?.date, since?.date, end.subtract(MIN_DAYS, "day").format("YYYY-MM-DD")].filter(Boolean).sort()[0]
	const start = dayjs(earliest)
	const days = end.diff(start, "day")
	const plotWidth = Math.max(1, box.width - box.left - box.right)
	const plotHeight = box.height - box.top - box.bottom
	const ticks = countTicks(Math.max(0, ...points.map((p) => p.total)))
	const x = (date) => box.left + (plotWidth * dayjs(date).diff(start, "day")) / days
	const y = (count) => box.top + plotHeight * (1 - count / ticks[ticks.length - 1])

	const line = (key) => {
		let path = `M${round(box.left)} ${round(y(0))}`
		for (const p of points) path += `H${round(x(p.date))}V${round(y(p[key]))}`
		return `${path}H${round(x(today))}`
	}
	const dateSteps = Math.max(1, Math.min(days, Math.floor(plotWidth / 110), 6))
	return {
		x,
		y,
		total: line("total"),
		closed: line("closed"),
		yTicks: ticks.map((count) => ({ count, y: y(count) })),
		xTicks: Array.from({ length: dateSteps + 1 }, (_, i) => start.add(Math.round((i * days) / dateSteps), "day").format("YYYY-MM-DD")).map((date) => ({
			date,
			x: x(date),
		})),
		/** The day nearest to a horizontal position, kept inside the plot. */
		dateAt: (px) => start.add(Math.min(days, Math.max(0, Math.round(((px - box.left) / plotWidth) * days))), "day").format("YYYY-MM-DD"),
	}
}

/** The next day to read with the arrow keys: the days on which a count changed, and today. */
export function stepDate(points, today, date, direction) {
	const dates = [...new Set([...points.map((p) => p.date), today])]
	if (!date) return direction > 0 ? dates[0] : dates[dates.length - 1]
	return (direction > 0 ? dates.find((d) => d > date) : dates.findLast((d) => d < date)) || date
}

/** Issues a day with one decimal: 3 in 7 days is 0.4. */
export function perDay(count, days) {
	return (Math.round((10 * count) / days) / 10).toFixed(1)
}

function round(value) {
	return Math.round(value * 10) / 10
}
