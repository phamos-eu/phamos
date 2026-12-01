import { defineConfig } from "vitest/config"
import path from "path"

// Unit tests for the configurator's shared logic (#2246): spa_shared/configurator, no DOM.
export default defineConfig({
	resolve: {
		alias: {
			"@": path.resolve(__dirname, "src"),
			"@spa": path.resolve(__dirname, "../spa_shared"),
		},
	},
	test: {
		include: ["../spa_shared/configurator/**/*.test.js", "src/**/*.test.js"],
		environment: "node",
		// Globals so test files outside this package need no `vitest` import to resolve.
		globals: true,
	},
})
