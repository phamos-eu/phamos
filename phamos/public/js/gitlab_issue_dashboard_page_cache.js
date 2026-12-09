// Frappe saves a Desk page in localStorage as `_page:<name>` and, on the next
// visit, uses that copy instead of asking the server. The `_dynamic_page` flag
// sits on the page doc, but the check looks at the docs array, so it never
// matches and the saved script stays. Drop the GitLab Issue Dashboard entry
// before Desk opens the page, so a reload runs the script from this deploy.
try {
	localStorage.removeItem("_page:gitlab-issue-dashboard");
} catch (e) {
	// Storage can be blocked. The page then stays on whatever Desk already has.
}
