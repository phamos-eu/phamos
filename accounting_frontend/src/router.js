import { createSpaRouter } from "@spa/router.js"
import CockpitChatPage from "@spa/views/CockpitChatPage.vue"
import spaConfig from "./config"
import AiAccountant from "./views/AiAccountant.vue"
import MonthlyImplementationSummariesInbox from "./views/MonthlyImplementationSummariesInbox.vue"
import PaymentsCalendar from "./views/PaymentsCalendar.vue"
import ReceiptReview from "./views/ReceiptReview.vue"
import ReceiptsList from "./views/ReceiptsList.vue"
import ReceiptsQueue from "./views/ReceiptsQueue.vue"
import ReceiptStatistics from "./views/ReceiptStatistics.vue"
import Receivables from "./views/Receivables.vue"

export default createSpaRouter({
	config: spaConfig,
	rootRedirect: "/receipts",
	routes: [
		// The cockpit's chat: one Raven channel for the cockpit (#2470)
		{ path: "/chat", name: "Chat", component: CockpitChatPage, props: { cockpit: "accounting" } },
		{
			path: "/receipts",
			name: "Receipts",
			component: ReceiptsQueue,
		},
		{
			path: "/receipts/all",
			name: "ReceiptsAll",
			component: ReceiptsList,
		},
		{
			path: "/receipts/calendar",
			name: "PaymentsCalendar",
			component: PaymentsCalendar,
		},
		{
			path: "/statistics",
			name: "ReceiptStatistics",
			component: ReceiptStatistics,
		},
		{
			path: "/receipts/:name",
			name: "ReceiptDetail",
			component: ReceiptReview,
			props: true,
		},
		{
			path: "/receivables",
			name: "Receivables",
			component: Receivables,
		},
		{
			path: "/ai-accountant",
			name: "AiAccountant",
			component: AiAccountant,
		},
		{
			path: "/monthly-implementation-summaries",
			name: "MisList",
			component: MonthlyImplementationSummariesInbox,
		},
		{
			path: "/monthly-implementation-summaries/:name",
			name: "MisDetail",
			component: MonthlyImplementationSummariesInbox,
			props: true,
		},
	],
})
