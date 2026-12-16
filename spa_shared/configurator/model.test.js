// Run with `yarn test` in configurator_frontend or `yarn test:spa` (vitest globals).
import {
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
	readFile,
	saveProgress,
	setFit,
	setModuleGoLive,
	specialDates,
	toggleModule,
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
	toggleModule(answers, "Sales")
	toggleModule(answers, "Accounting", 5)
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

	it("cleans values the doctype would refuse", () => {
		const content = JSON.stringify({
			schema: 1,
			answers: {
				main_interest: "<script>",
				modules: [{ module: "Sales", target_level: 9 }, { module: "Sales", target_level: 2 }],
				priority_order: "time,time",
				planned_hours_per_week: "lots",
				start_date: "tomorrow",
				hacked: true,
			},
		})
		const { answers } = readFile(content, OFFERED)
		expect(answers.main_interest).toBe("")
		expect(answers.modules).toEqual([{ module: "Sales", target_level: 4, fit: "", go_live_date: "", comments: "" }])
		expect(answers.priority_order).toBe("")
		expect(answers.planned_hours_per_week).toBe(null)
		expect(answers.start_date).toBe("")
		expect(answers).not.toHaveProperty("hacked")
	})
})

describe("choosing modules (#2375)", () => {
	it("starts with nothing chosen and stores a chosen module at level 4", () => {
		const answers = emptyAnswers()
		expect(answers.modules).toEqual([])
		toggleModule(answers, "Sales")
		expect(answers.modules).toEqual([{ module: "Sales", target_level: 4, fit: "", go_live_date: "", comments: "" }])
		toggleModule(answers, "Sales")
		expect(answers.modules).toEqual([])
	})
})

describe("fit (#2376)", () => {
	it("starts empty, takes the four choices, drops anything else", () => {
		const answers = emptyAnswers()
		toggleModule(answers, "Sales")
		expect(answers.modules[0].fit).toBe("")
		setFit(answers, "Sales", "Adapted")
		expect(answers.modules[0].fit).toBe("Adapted")
		setFit(answers, "Sales", "Not sure")
		expect(answers.modules[0].fit).toBe("Not sure")
		setFit(answers, "Sales", "Everything")
		expect(answers.modules[0].fit).toBe("")
	})

	it("survives the file round trip; older files without fit load as empty", () => {
		const answers = emptyAnswers()
		toggleModule(answers, "Sales")
		setFit(answers, "Sales", "Custom")
		const file = buildFile(answers, ["Sales"], new Date("2026-12-16"))
		expect(readFile(file.content, { modules: ["Sales"] }).answers.modules[0].fit).toBe("Custom")
		const old = JSON.parse(file.content)
		delete old.answers.modules[0].fit
		expect(readFile(JSON.stringify(old), { modules: ["Sales"] }).answers.modules[0].fit).toBe("")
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
			{ module: "Sales", target_level: 4, fit: "", go_live_date: "", comments: "" },
			{ module: "Accounting", target_level: 4, fit: "", go_live_date: "", comments: "" },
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
