/**
 * The fields of the appointment form (#2483) as the browser's date and time inputs have them, and
 * back. Half-typed dates give invalid Dates, never wrong ones. Free of Vue and the DOM.
 */
import { addDays, fromIso, toIso } from "../configurator/weeks.js"
import { hourMinute } from "./text.js"

// What an appointment that lasted whole days gets when it is given hours
const MORNING = { startTime: "09:00", endTime: "10:00" }
const DAY_MS = 24 * 60 * 60 * 1000

/** From values (see edit.js) to fields. */
export function fieldsOf(values) {
	const { title, location, description, allDay, start, end } = values
	const times = allDay ? MORNING : { startTime: hourMinute(start), endTime: hourMinute(end) }
	return { title, location, description, private: values.private, allDay, startDay: toIso(start), endDay: toIso(end), ...times }
}

/** A day of four digits; while a year is typed, the browser already reports "0202-12-24". */
function dayOf(iso) {
	return /^[12]\d{3}-\d{2}-\d{2}$/.test(iso) ? fromIso(iso) : new Date(NaN)
}

function momentOf(iso, time) {
	const day = dayOf(iso)
	const [hours, minutes] = String(time || "").split(":").map(Number)
	return new Date(day.getFullYear(), day.getMonth(), day.getDate(), hours, minutes)
}

export function valuesFrom(fields) {
	const { title, location, description, allDay } = fields
	return {
		title,
		location,
		description,
		allDay,
		private: fields.private,
		start: allDay ? dayOf(fields.startDay) : momentOf(fields.startDay, fields.startTime),
		end: allDay ? dayOf(fields.endDay) : momentOf(fields.endDay, fields.endTime),
	}
}

/** End fields that keep the length after the start moved from `day` and `time`; {} if one is half typed. */
export function movedEnd(fields, day, time) {
	const days = Math.round((dayOf(fields.startDay) - dayOf(day)) / DAY_MS)
	if (fields.allDay) return Number.isNaN(days) ? {} : { endDay: toIso(addDays(dayOf(fields.endDay), days)) }
	const minutes = (momentOf("2000-01-01", fields.startTime) - momentOf("2000-01-01", time)) / 60000
	const end = momentOf(fields.endDay, fields.endTime)
	const next = new Date(end.getFullYear(), end.getMonth(), end.getDate() + days, end.getHours(), end.getMinutes() + minutes)
	return Number.isNaN(next.getTime()) ? {} : { endDay: toIso(next), endTime: hourMinute(next) }
}
