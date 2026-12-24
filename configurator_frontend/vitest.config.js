import { defineConfig } from "vitest/config"
import vue from "@vitejs/plugin-vue"
import path from "path"

// Unit tests for the configurator's shared logic (#2246): spa_shared/configurator, no DOM.
// Components are rendered to a string (vue/server-renderer) where a test needs one (#931).
export default defineConfig({
	plugins: [vue()],
	resolve: {
		alias: {
			"@": path.resolve(__dirname, "src"),
			"@spa": path.resolve(__dirname, "../spa_shared"),
			// spa_shared is outside this package: resolve vue from here, like vite.config.js.
			vue: path.resolve(__dirname, "node_modules/vue"),
		},
	},
	test: {
		include: ["../spa_shared/configurator/**/*.test.js", "src/**/*.test.js"],
		environment: "node",
		// Globals so test files outside this package need no `vitest` import to resolve.
		globals: true,
	},
})
