import { createSpaRouter } from "@spa/router.js"
import ChecklistsHome from "@spa/views/ChecklistsHome.vue"
import CockpitChatPage from "@spa/views/CockpitChatPage.vue"
import TodosInbox from "./views/TodosInbox.vue"
import TodosHome from "./views/TodosHome.vue"
import TodosMatrix from "./views/TodosMatrix.vue"
import CheckinsHome from "./views/CheckinsHome.vue"
import CheckinsList from "./views/CheckinsList.vue"
import MyCalendar from "./views/MyCalendar.vue"
import MyContract from "./views/MyContract.vue"
import MyLeave from "./views/MyLeave.vue"
import MyReceipts from "./views/MyReceipts.vue"
import Estimates from "./views/Estimates.vue"
import Ideas from "./views/Ideas.vue"
import IdeaDetail from "./views/IdeaDetail.vue"
import IdeaWrite from "./views/IdeaWrite.vue"
import IdeasVote from "./views/IdeasVote.vue"
import IdeaVoteDetail from "./views/IdeaVoteDetail.vue"
import IssuesHome from "./views/IssuesHome.vue"
import TasksHome from "./views/TasksHome.vue"
import TodosPlan from "./views/TodosPlan.vue"
import spaConfig from "./config"
import TodosFocus from "./views/TodosFocus.vue"
import { ensureFocusLoaded } from "./focusStore.js"

const router = createSpaRouter({
	config: spaConfig,
	rootRedirect: "/todos/plan", // My Day answers "what do I do now" (#1602)
	routes: [
		// The channel linked in Cockpit Settings, e.g. the Town Square (#2473)
		{ path: "/chat", name: "Chat", component: CockpitChatPage, props: { cockpit: "personal" } },
		{ path: "/todos", name: "Todos", component: TodosHome },
		{ path: "/todos/list", name: "TodosList", component: TodosInbox },
		{ path: "/todos/list/:name", name: "TodoDetail", component: TodosInbox, props: true },
		{ path: "/todos/matrix", name: "TodosMatrix", component: TodosMatrix },
		{ path: "/todos/focus", name: "TodosFocus", component: TodosFocus },
		{ path: "/todos/plan/:date?", name: "TodosPlan", component: TodosPlan },
		// My Calendar (#2479)
		{ path: "/calendar/:date?", name: "MyCalendar", component: MyCalendar, props: true },
		{ path: "/checklists/home", name: "ChecklistsHome", component: ChecklistsHome },
		{ path: "/checkins", name: "Checkins", component: CheckinsHome },
		{ path: "/checkins/list", name: "CheckinsList", component: CheckinsList },
		{ path: "/contract", name: "MyContract", component: MyContract },
		// My Leave (#1714)
		{ path: "/leave", name: "MyLeave", component: MyLeave },
		{ path: "/leave/:name", name: "MyLeaveDetail", component: MyLeave, props: true },
		// My Accounting Receipts (#2297)
		{ path: "/receipts", name: "MyReceipts", component: MyReceipts },
		{ path: "/receipts/:name", name: "MyReceiptDetail", component: MyReceipts, props: true },
		// Estimating past projects (#2571)
		{ path: "/estimates", name: "Estimates", component: Estimates },
		// Ideas (#1771)
		{ path: "/ideas", name: "Ideas", component: Ideas },
		// Hand in for vote (#1842); before /ideas/:name so "vote" is never read as an idea.
		{ path: "/ideas/vote", name: "IdeasVote", component: IdeasVote },
		{ path: "/ideas/vote/:name", name: "IdeaVoteDetail", component: IdeaVoteDetail, props: true },
		{ path: "/ideas/:name", name: "IdeaDetail", component: IdeaDetail, props: true },
		{ path: "/ideas/:name/write", name: "IdeaWrite", component: IdeaWrite, props: true },
		// Own start pages for Issues and Tasks (#1604); they replace the shared empty ones.
		{ path: "/issues", name: "Issues", component: IssuesHome },
		{ path: "/tasks", name: "Tasks", component: TasksHome },
	],
})

// While a focus session runs, the cockpit shows only the focus view (#1556). Leaving the
// session (always possible there) unlocks the rest again.
router.beforeEach(async (to) => {
	if (to.name === "TodosFocus") return true
	const session = await ensureFocusLoaded()
	return session ? { name: "TodosFocus" } : true
})

export default router
