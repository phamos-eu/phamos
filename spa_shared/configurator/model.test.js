// Run with `yarn test` in configurator_frontend or `yarn test:spa` (vitest globals).
import {
	addFromLink,
	addModule,
	buildFile,
	catalogHash,
	ConfiguratorFileError,
	dependencyHints,
	emptyAnswers,
	groupedByKind,
	loadProgress,
	markAnswered,
	markSkipped,
	markUndecided,
	readFile,
	saveProgress,
	setModuleGoLive,
	setModuleWentLive,
	specialDates,
	toggleModule,
	shownOrder,
	moveItem,
	normalizeAnswers,
	setDepth,
	depthOf,
} from "./model.js"

const CATALOG = [
	{ name: "Accounting", title: "Accounting", dependencies: [] },
	{
		name: "Sales",
		title: "Sales",
		dependencies: [{ module: "Accounting", strength: "High", strength_label: "High", reason: "Invoices are booked." }],
	},
	{ name: "CRM", title: "CRM", dependencies: [{ module: "Retired", strength: "Low", reason: "" }] },
]
const OFFERED = { modules: CATALOG.map((m) => m.name), hosting: ["Cloud"], sla: ["Gold"] }

function filled() {
	const answers = emptyAnswers()
	answers.main_interest = "ERPNext"
	answers.used_erpnext_before = "No"
	answers.number_of_users = 37
	toggleModule(answers, "Sales")
	setDepth(answers, "Accounting", 8)
	answers.modules[0].comments = "Quotes and orders"
	answers.hosting = "Cloud"
	answers.sla = "Gold"
	answers.start_date = "2027-01-15"
	answers.go_live_target = "2027-06-01"
	answers.planned_hours_per_week = 12
	answers.priority_order = "budget,time,scope"
	answers.answers.migration = "open_items"
	answers.answers.integrations = ["DATEV", "Shopify"]
	answers.answers.training = "key_users"
	answers.answers.special_dates = [{ date: "2027-06-30", label: "Fiscal year end" }, { date: "", label: "No changes in December" }]
	setModuleGoLive(answers, "Accounting", "2027-03-01")
	answers.answers.different = "We rent machines"
	answers.answers.challenge = "Excel lists"
	answers.answers.wish = "One place for everything"
	markSkipped(answers, "planned_hours_per_week")
	markSkipped(answers, "training", true)
	return answers
}

describe("download and re-upload", () => {
	it("gives the same answers after a round trip", () => {
		const answers = filled()
		const file = buildFile(answers, OFFERED.modules, new Date(2027, 0, 5))
		expect(file.filename).toBe("phamos-configuration-2027-01-05.json")
		const data = JSON.parse(file.content)
		expect(data.schema).toBe(1)
		expect(data.catalog).toBe(catalogHash(OFFERED.modules))
		expect(data.answers.answers.schema).toBe(1)

		const back = readFile(file.content, OFFERED)
		expect(back.dropped).toEqual([])
		expect(back.answers).toEqual(answers)
	})

	it("refuses an unknown schema", () => {
		const content = JSON.stringify({ schema: 2, catalog: "x", answers: emptyAnswers() })
		expect(() => readFile(content, OFFERED)).toThrow(ConfiguratorFileError)
		try {
			readFile(content, OFFERED)
		} catch (e) {
			expect(e.code).toBe("schema")
		}
		const inner = JSON.parse(buildFile(emptyAnswers(), [], new Date()).content)
		inner.answers.answers.schema = 7
		expect(() => readFile(JSON.stringify(inner), OFFERED)).toThrow("schema")
	})

	it("refuses what is not a configuration file", () => {
		for (const content of ["not json", "[]", '{"schema": 1}', "null"]) {
			expect(() => readFile(content, OFFERED)).toThrow("unreadable")
		}
	})

	it("lists the modules and options that are no longer offered", () => {
		const answers = filled()
		toggleModule(answers, "Retired")
		const file = buildFile(answers, [...OFFERED.modules, "Retired"]).content
		const { answers: back, dropped } = readFile(file, { modules: OFFERED.modules, hosting: [], sla: ["Gold"] })
		expect(dropped).toEqual(["Retired", "Cloud"])
		expect(back.modules.map((r) => r.module)).toEqual(["Sales", "Accounting"])
		expect(back.hosting).toBe("")
		expect(back.sla).toBe("Gold")
	})

	it("loads a file from before the number of users (#2569), and keeps only numbers that can be", () => {
		const read = (answers) => readFile(JSON.stringify({ schema: 1, answers }), OFFERED).answers.number_of_users
		expect(read({ main_interest: "ERPNext" })).toBe(null)
		for (const value of [0, -4, "", null, 100001]) expect(read({ number_of_users: value })).toBe(null)
		expect(read({ number_of_users: "25" })).toBe(25)
	})

	it("cleans values the doctype would refuse", () => {
		const content = JSON.stringify({
			schema: 1,
			answers: {
				main_interest: "<script>",
				modules: [{ module: "Sales", target_level: 9, felt_depth: 42 }, { module: "Sales", target_level: 2 }, { module: "Accounting" }],
				priority_order: "time,time",
				planned_hours_per_week: "lots",
				number_of_users: "many",
				start_date: "tomorrow",
				hacked: true,
			},
		})
		const { answers } = readFile(content, OFFERED)
		expect(answers.main_interest).toBe("")
		// a felt depth is cut to 10; a file from before #2381 has none and gets the click default 5
		expect(answers.modules).toEqual([
			{ module: "Sales", target_level: 4, felt_depth: 10, go_live_date: "", comments: "" },
			{ module: "Accounting", target_level: 4, felt_depth: 5, go_live_date: "", comments: "" },
		])
		expect(answers.priority_order).toBe("")
		expect(answers.planned_hours_per_week).toBe(null)
		expect(answers.number_of_users).toBe(null)
		expect(answers.start_date).toBe("")
		expect(answers).not.toHaveProperty("hacked")
	})
})

describe("choosing modules (#2375)", () => {
	it("starts with nothing chosen and stores a chosen module at level 4", () => {
		const answers = emptyAnswers()
		expect(answers.modules).toEqual([])
		toggleModule(answers, "Sales")
		expect(answers.modules).toEqual([{ module: "Sales", target_level: 4, felt_depth: 5, go_live_date: "", comments: "" }])
		toggleModule(answers, "Sales")
		expect(answers.modules).toEqual([])
	})
})

describe("felt depth (#2381)", () => {
	it("the slider chooses: above 0 chooses the module, 0 forgets it", () => {
		const answers = emptyAnswers()
		expect(depthOf(answers, "Sales")).toBe(0)
		setDepth(answers, "Sales", 7)
		expect(answers.modules).toEqual([{ module: "Sales", target_level: 4, felt_depth: 7, go_live_date: "", comments: "" }])
		answers.modules[0].comments = "kept"
		setDepth(answers, "Sales", 3)
		expect(answers.modules[0]).toMatchObject({ felt_depth: 3, comments: "kept" })
		setDepth(answers, "Sales", 0)
		expect(answers.modules).toEqual([])
		expect(depthOf(answers, "Sales")).toBe(0)
	})

	it("keeps the depth to whole numbers from 0 to 10", () => {
		const answers = emptyAnswers()
		setDepth(answers, "Sales", 14)
		expect(depthOf(answers, "Sales")).toBe(10)
		setDepth(answers, "Sales", "6.6")
		expect(depthOf(answers, "Sales")).toBe(7)
		setDepth(answers, "Sales", "abc")
		expect(answers.modules).toEqual([])
	})

	it("a click on a chosen card forgets it whatever its depth", () => {
		const answers = emptyAnswers()
		setDepth(answers, "Sales", 9)
		toggleModule(answers, "Sales")
		expect(answers.modules).toEqual([])
	})

	it("survives the download and re-upload", () => {
		const answers = emptyAnswers()
		setDepth(answers, "Sales", 8)
		const { answers: back } = readFile(buildFile(answers, OFFERED.modules).content, OFFERED)
		expect(depthOf(back, "Sales")).toBe(8)
	})
})

describe("start and go-live (#2379)", () => {
	it("a go-live before the start goes, the start stays; Mondays survive the file", () => {
		const answers = emptyAnswers()
		answers.start_date = "2027-03-01"
		answers.go_live_target = "2027-01-04"
		const file = buildFile(answers, [], new Date("2026-12-16"))
		const back = readFile(file.content, { modules: [] }).answers
		expect(back.start_date).toBe("2027-03-01")
		expect(back.go_live_target).toBe("")
		answers.go_live_target = "2027-06-07"
		const again = readFile(buildFile(answers, [], new Date("2026-12-16")).content, { modules: [] }).answers
		expect([again.start_date, again.go_live_target]).toEqual(["2027-03-01", "2027-06-07"])
	})
})

describe("not decided yet (#2378)", () => {
	it("stores nothing and stays unknown for phamos, but is an answer, not a skipped question", () => {
		const answers = emptyAnswers()
		markSkipped(answers, "hosting", true) // "I don't know" first
		answers.hosting = ""
		markUndecided(answers, "hosting")
		expect(answers.skipped).not.toContain("hosting")
		expect(answers.answers.unknown).toEqual(["hosting"])
		markUndecided(answers, "hosting")
		expect(answers.answers.unknown).toEqual(["hosting"])
		answers.hosting = "Cloud"
		markAnswered(answers, "hosting")
		expect(answers.skipped).not.toContain("hosting")
		expect(answers.answers.unknown).not.toContain("hosting")
	})
})

describe("other apps (#2377)", () => {
	it("start empty, are trimmed and limited, and survive the file round trip", () => {
		const answers = emptyAnswers()
		expect(answers.answers.other_apps).toEqual([])
		answers.answers.other_apps = ["  Insights ", "", "x".repeat(200), ...Array(40).fill("App")]
		const file = buildFile(answers, [], new Date("2026-12-16"))
		const back = readFile(file.content, { modules: [] }).answers.answers.other_apps
		expect(back[0]).toBe("Insights")
		expect(back[1]).toHaveLength(140)
		expect(back.length).toBeLessThanOrEqual(30)
	})
})

describe("dependency hints", () => {
	it("shows what Sales usually needs and adds nothing by itself", () => {
		const answers = emptyAnswers()
		toggleModule(answers, "Sales")
		const hints = dependencyHints(answers, CATALOG)
		expect(hints).toEqual([
			{ for: "Sales", module: "Accounting", title: "Accounting", strength: "High", strength_label: "High",
				reason: "Invoices are booked." },
		])
		expect(answers.modules.map((r) => r.module)).toEqual(["Sales"])
	})

	it("adds the module only on request, at the default level, and the hint goes away", () => {
		const answers = emptyAnswers()
		toggleModule(answers, "Sales")
		addModule(answers, "Accounting")
		expect(answers.modules).toEqual([
			{ module: "Sales", target_level: 4, felt_depth: 5, go_live_date: "", comments: "" },
			{ module: "Accounting", target_level: 4, felt_depth: 5, go_live_date: "", comments: "" },
		])
		expect(dependencyHints(answers, CATALOG)).toEqual([])
	})

	it("leaves out modules the catalog does not offer", () => {
		const answers = emptyAnswers()
		toggleModule(answers, "CRM")
		expect(dependencyHints(answers, CATALOG)).toEqual([])
	})
})

describe("skipped questions", () => {
	it("records skip and don't know, and forgets them once answered", () => {
		const answers = emptyAnswers()
		markSkipped(answers, "hosting")
		markSkipped(answers, "sla", true)
		expect(answers.skipped).toEqual(["hosting", "sla"])
		expect(answers.answers.unknown).toEqual(["sla"])
		markSkipped(answers, "sla")
		expect(answers.answers.unknown).toEqual([])
		markAnswered(answers, "hosting")
		expect(answers.skipped).toEqual(["sla"])
	})
})

describe("browser storage", () => {
	it("saves and loads progress, and survives a storage that refuses", () => {
		const store = new Map()
		const storage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) }
		expect(saveProgress(storage, filled(), "B")).toBe(true)
		expect(loadProgress(storage)).toEqual({ answers: filled(), screen: "B" })

		const broken = {
			getItem() {
				throw new Error("SecurityError")
			},
			setItem() {
				throw new Error("QuotaExceededError")
			},
		}
		expect(saveProgress(broken, filled(), "B")).toBe(false)
		expect(loadProgress(broken)).toBe(null)
		expect(loadProgress(undefined)).toBe(null)
	})
})

describe("dates", () => {
	it("keeps date rows with a date or a label and drops the rest", () => {
		expect(
			specialDates([{ date: "2027-06-30", label: " Fiscal year end " }, { date: "soon", label: "" }, null, { label: "Busy season" }])
		).toEqual([
			{ date: "2027-06-30", label: "Fiscal year end" },
			{ date: "", label: "Busy season" },
		])
	})

	it("turns an old free text into one row", () => {
		expect(specialDates("Fiscal year ends in June")).toEqual([{ date: "", label: "Fiscal year ends in June" }])
		expect(specialDates("  ")).toEqual([])
	})

	it("sets a module's go-live date, and only a real date", () => {
		const answers = emptyAnswers()
		toggleModule(answers, "Sales")
		setModuleGoLive(answers, "Sales", "2027-04-01")
		expect(answers.modules[0].go_live_date).toBe("2027-04-01")
		setModuleGoLive(answers, "Sales", "next spring")
		expect(answers.modules[0].go_live_date).toBe("")
	})
})

describe("cards grouped by kind", () => {
	it("orders entries so the shortcut numbers run through the groups in order", () => {
		const catalog = [
			{ name: "HR", kind_label: "Official app" },
			{ name: "E-Invoice", kind_label: "Community app" },
			{ name: "Helpdesk", kind_label: "Official app" },
			{ name: "Webshop", kind_label: "Community app" },
		]
		expect(groupedByKind(catalog).map((m) => m.name)).toEqual(["HR", "Helpdesk", "E-Invoice", "Webshop"])
	})
})

describe("priority ranking by dragging (#2382)", () => {
	const KEYS = ["time", "budget", "scope"]

	it("shows the stored order, else the screen's order", () => {
		expect(shownOrder("", KEYS)).toEqual(KEYS)
		expect(shownOrder("scope,time,budget", KEYS)).toEqual(["scope", "time", "budget"])
		// an older, partial ranking keeps its picks on top
		expect(shownOrder("budget", KEYS)).toEqual(["budget", "time", "scope"])
		expect(shownOrder("nope,scope", KEYS)).toEqual(["scope", "time", "budget"])
	})

	it("moves one entry up or down and leaves the list it was given alone", () => {
		const list = ["time", "budget", "scope"]
		expect(moveItem(list, 2, 0)).toEqual(["scope", "time", "budget"])
		expect(moveItem(list, 0, 1)).toEqual(["budget", "time", "scope"])
		expect(moveItem(list, 0, 9)).toEqual(["budget", "scope", "time"])
		expect(moveItem(list, 5, 0)).toEqual(list)
		expect(list).toEqual(["time", "budget", "scope"])
	})
})

describe("a module from a link (#2546)", () => {
	const catalog = [
		{ name: "Accounting", kind: "ERPNext module" },
		{ name: "CRM", kind: "ERPNext module" },
		{ name: "Helpdesk", kind: "Frappe app" },
	]

	it("is added next to the modules chosen before", () => {
		const answers = emptyAnswers()
		markSkipped(answers, "modules")
		expect(addFromLink(answers, "Accounting", catalog).name).toBe("Accounting")
		setDepth(answers, "Accounting", 8)
		addFromLink(answers, "CRM", catalog)
		addFromLink(answers, "Accounting", catalog) // again: stays chosen, keeps its depth
		expect(answers.modules.map((row) => [row.module, row.felt_depth])).toEqual([["Accounting", 8], ["CRM", 5]])
		expect(answers.skipped).toEqual([])
	})

	it("counts an app for the apps question", () => {
		const answers = emptyAnswers()
		markSkipped(answers, "modules")
		markSkipped(answers, "apps")
		addFromLink(answers, "Helpdesk", catalog)
		expect(answers.skipped).toEqual(["modules"])
	})

	it("changes nothing when it is not offered or missing", () => {
		const answers = emptyAnswers()
		for (const name of ["", "Unknown"]) expect(addFromLink(answers, name, catalog)).toBe(null)
		expect(answers).toEqual(emptyAnswers())
	})
})

describe("the day a module went live (#2571)", () => {
	it("is kept, cleared with an empty date, and left out when it was never there", () => {
		const answers = normalizeAnswers({ modules: [{ module: "Sales", went_live_on: "2026-03-20" }, { module: "HR" }] })
		expect(answers.modules[0].went_live_on).toBe("2026-03-20")
		expect("went_live_on" in answers.modules[1]).toBe(false)
		setModuleWentLive(answers, "Sales", "")
		// "" survives a reload, so the server clears the stored date
		expect(normalizeAnswers(answers).modules[0].went_live_on).toBe("")
	})
})
