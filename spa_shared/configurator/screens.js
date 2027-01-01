// Stages and screens of the configurator (#2246). One question per screen, except the card grids
// of modules and apps. Texts are English source strings, translated through the `__` passed in, so
// `bench get-untranslated` finds every one of them here.
//
// Screen types: intro, choice, cards (modules or apps), items (hosting / SLA), list, date, golive
// (whole system and per module), dates (a table of dates), number, text, rank, summary.
// `key` is what Skip and "I don't know" record in `skipped`.

import { MAX_HOURS, MAX_USERS } from "./model.js"

/** @param {(text: string, replace?: any[]) => string} __ */
export function buildStages(__) {
	// `intro`: shown before the stage's first question until the visitor clicks "Got it".
	return [
		{ id: "A", title: __("Start"), hint: __("Less than a minute") },
		{
			id: "B",
			title: __("Modules"),
			hint: __("2–3 minutes"),
			intro: [
				__("ERPNext is made of modules such as Sales, Purchase, Inventory and Accounting. Choose the ones you want to use."),
				__("For each module you set how deeply it should reach into your work: from 0, not needed, to 10, deeply in all processes. Some modules work best together; we tell you when one usually needs another, and why."),
			],
		},
		{
			id: "C",
			title: __("Add-ons and apps"),
			hint: __("2 minutes"),
			intro: [
				__("Apps add what ERPNext does not cover on its own: official Frappe apps such as HR & Payroll or Helpdesk, apps we built, and community apps many companies use, such as ALYF E-Invoice."),
				__("Next to each app you see how often our customers use it."),
			],
		},
		{
			id: "D",
			title: __("Hosting and support"),
			hint: __("2 minutes"),
			intro: [
				__("Here you decide how your system is run: where it is hosted, which support you want after go-live, which data we take over, which systems it should talk to and who needs training."),
				__("Every question is optional. If you don't know yet, say so: we will clarify it together."),
			],
		},
		{
			id: "E",
			title: __("Dates and priorities"),
			hint: __("2 minutes"),
			intro: [
				__("A few dates and the time your team can give let us sketch a first timeline."),
				__("Rough answers are fine, and you can change them at any time."),
			],
		},
		{
			id: "F",
			title: __("What is special"),
			hint: __("1–2 minutes"),
			intro: [
				__("Three short questions to answer in your own words: what makes your business different, what is hard today and what you wish for."),
				__("They are optional, but they help us most to understand you. Each question shows examples from other companies."),
			],
		},
		{ id: "H", title: __("Summary"), hint: __("1 minute") },
	]
}

/**
 * @param {(text: string, replace?: any[]) => string} __
 * @param {{hosting: any[], sla: any[], apps: any[]}} available screens without options are left out
 */
export function buildScreens(__, available = { hosting: [], sla: [], apps: [] }) {
	const screens = [
		{ id: "intro", stage: "A", type: "intro" },
		{
			id: "main_interest",
			stage: "A",
			type: "choice",
			key: "main_interest",
			field: "main_interest",
			unknownValue: "Not sure",
			question: __("What are you mainly interested in?"),
			why: __("Frappe is the framework, ERPNext the business software built on it. It tells us where to start."),
			options: [
				{ value: "Frappe", label: __("Frappe"), help: __("The framework for your own apps and processes") },
				{ value: "ERPNext", label: __("ERPNext"), help: __("Business software for sales, purchasing, stock, accounting and more") },
				{ value: "Not sure", label: __("Not sure yet"), help: __("We will find out together") },
			],
		},
		{
			id: "used_erpnext_before",
			stage: "A",
			type: "choice",
			key: "used_erpnext_before",
			field: "used_erpnext_before",
			unknownValue: "Unknown",
			question: __("Have you worked with ERPNext before?"),
			why: __("With some experience we can go faster; without it we plan more time for training."),
			options: [
				{ value: "Yes", label: __("Yes") },
				{ value: "No", label: __("No") },
				{ value: "Unknown", label: __("Not sure") },
			],
		},
		{
			id: "modules",
			stage: "B",
			type: "cards",
			key: "modules",
			kinds: ["ERPNext module"],
			question: __("Which modules do you need?"),
			why: __("The modules you choose decide most of the effort."),
		},
		{
			id: "apps",
			stage: "C",
			type: "cards",
			key: "apps",
			kinds: "other",
			question: __("Which add-ons and apps would help you?"),
			why: __("Apps add what ERPNext does not cover, for example HR and payroll or a helpdesk."),
			// under the cards: apps the catalog doesn't list (#2377)
			other: {
				type: "list",
				answer: "other_apps",
				question: __("Other apps we don't list"),
				placeholder: __("For example an app from the Frappe marketplace"),
			},
		},
		{
			id: "number_of_users",
			stage: "D",
			type: "number",
			key: "number_of_users",
			field: "number_of_users",
			question: __("How many people will work in the system?"),
			why: __("More people means more training, more roles and more data."),
			unit: __("people"),
			min: 1,
			max: MAX_USERS,
		},
		{
			// hosting and support as two tables on one screen (#2378); a block without Items is left out
			id: "operation",
			stage: "D",
			type: "operation",
			key: "operation",
			question: __("How should your system run?"),
			why: __("Both are optional: if you don't know yet, we advise you."),
			blocks: [
				{
					key: "hosting",
					field: "hosting",
					source: "hosting",
					title: __("Hosting: where your system runs"),
					intro: __("Hosting decides who runs updates and backups."),
				},
				{
					key: "sla",
					field: "sla",
					source: "sla",
					title: __("Support: how quickly we help once you are live"),
					intro: __("How quickly we answer once you work with the system every day."),
				},
			],
		},
		{
			id: "migration",
			stage: "D",
			type: "choice",
			key: "migration",
			answer: "migration",
			question: __("Which data should we take over from your current system?"),
			why: __("Taking data over is often a large part of the work."),
			options: [
				{ value: "none", label: __("Nothing, we start fresh") },
				{ value: "master_data", label: __("Master data"), help: __("Customers, suppliers, items") },
				{ value: "open_items", label: __("Master data and open invoices and orders") },
				{ value: "history", label: __("Everything, including past years") },
			],
		},
		{
			id: "integrations",
			stage: "D",
			type: "list",
			key: "integrations",
			answer: "integrations",
			question: __("Which other systems should ERPNext talk to?"),
			why: __("Every connection to another system is planned and tested on its own."),
			placeholder: __("For example DATEV, Shopify, your bank"),
		},
		{
			id: "training",
			stage: "D",
			type: "choice",
			key: "training",
			answer: "training",
			question: __("Who should we train?"),
			why: __("Training is planned per group of people."),
			options: [
				{ value: "none", label: __("No training needed") },
				{ value: "key_users", label: __("Key users"), help: __("They train their colleagues") },
				{ value: "all_users", label: __("Everyone who will use the system") },
			],
		},
		{
			// start and go-live as weeks in one calendar (#2379); per-module go-live weeks on the same screen
			id: "timeline",
			stage: "E",
			type: "timeline",
			key: "timeline",
			question: __("When should the project begin with us, and when should you be live?"),
			why: __("We mean the first joint workshop. From then on your team and ours work together. You go live later."),
			blocks: [
				{ key: "start_date", field: "start_date", title: __("Project start") },
				{ key: "go_live_target", field: "go_live_target", title: __("Live by") },
			],
		},
		{
			id: "special_dates",
			stage: "E",
			type: "dates",
			key: "special_dates",
			answer: "special_dates",
			question: __("Are there dates we should know about?"),
			why: __("For example the end of your fiscal year, a busy season or holidays."),
			suggestions: [
				__("Fiscal year end"),
				__("Inventory count"),
				__("Busy season"),
				__("Company holidays"),
				__("Trade fair"),
				__("Annual audit"),
				__("New price lists"),
			],
		},
		{
			id: "planned_hours_per_week",
			stage: "E",
			type: "number",
			key: "planned_hours_per_week",
			field: "planned_hours_per_week",
			question: __("How many hours a week can your team spend on the project?"),
			why: __("Your team's time is often what sets the pace."),
			unit: __("hours a week"),
			min: 0,
			max: MAX_HOURS,
		},
		{
			id: "priority_order",
			stage: "E",
			type: "rank",
			key: "priority_order",
			field: "priority_order",
			question: __("What matters most to you?"),
			why: __("When something has to give, we know what to protect first."),
			options: [
				{ value: "time", label: __("Go-Live Date") },
				{ value: "budget", label: __("Budget") },
				{ value: "scope", label: __("Scope") },
			],
		},
		{
			id: "different",
			stage: "F",
			type: "text",
			key: "different",
			answer: "different",
			question: __("What do you do differently from others in your industry?"),
			why: __("What makes you different is usually what the system has to support well."),
			examples: [
				__("We rent out machines and also sell spare parts."),
				__("Every order is made to measure."),
				__("We bill per project milestone, not per hour."),
			],
		},
		{
			id: "challenge",
			stage: "F",
			type: "text",
			key: "challenge",
			answer: "challenge",
			question: __("What is your biggest challenge today?"),
			why: __("We start where it helps you most."),
			examples: [
				__("Our stock figures are never right."),
				__("Quotes take days because prices are in many lists."),
				__("Month-end closing takes two weeks."),
			],
		},
		{
			id: "wish",
			stage: "F",
			type: "text",
			key: "wish",
			answer: "wish",
			question: __("If you could wish for one thing, what would it be?"),
			why: __("It helps us understand what success means to you."),
			examples: [
				__("One place where everyone sees the same numbers."),
				__("Invoices that go out by themselves."),
				__("Knowing every morning what is due today."),
			],
		},
		{ id: "summary", stage: "H", type: "summary" },
	]
	return screens.filter((screen) => {
		if (screen.type === "items") return (available[screen.source] || []).length > 0
		if (screen.type === "operation") return screen.blocks.some((block) => (available[block.source] || []).length > 0)
		// without catalog apps the screen stays for apps the visitor types in (#2377)
		if (screen.id === "apps") return (available.apps || []).length > 0 || Boolean(screen.other)
		return true
	})
}

/** Whether `screen` is the last of its stage, where "Download my answers" is offered. */
export function isStageEnd(screens, index) {
	const next = screens[index + 1]
	return !next || next.stage !== screens[index].stage
}
