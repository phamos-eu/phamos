import { defineConfig } from "vite"
import vue from "@vitejs/plugin-vue"
import path from "path"
import fs from "fs"

// The configurator (#2246): a small guest SPA. Step components live in spa_shared/configurator.
export default defineConfig({
	server: {
		port: 8090,
		proxy: getProxyOptions(),
		allowedHosts: true,
	},
	plugins: [vue()],
	resolve: {
		alias: {
			"@": path.resolve(__dirname, "src"),
			"@spa": path.resolve(__dirname, "../spa_shared"),
			// Resolve shared deps from this SPA's node_modules (spa_shared is outside root)
			vue: path.resolve(__dirname, "node_modules/vue"),
			"frappe-ui": path.resolve(__dirname, "node_modules/frappe-ui"),
			"vue-router": path.resolve(__dirname, "node_modules/vue-router"),
		},
		dedupe: ["vue", "vue-router", "frappe-ui"],
	},
	build: {
		outDir: "../phamos/public/configurator",
		emptyOutDir: true,
		target: "es2015",
		sourcemap: true,
	},
	optimizeDeps: {
		include: ["frappe-ui > feather-icons", "tailwind.config.js"],
	},
})

function getProxyOptions() {
	const config = getCommonSiteConfig()
	const webserver_port = config ? config.webserver_port : 8000
	return {
		"^/(app|login|api|assets|files|private)": {
			target: `http://127.0.0.1:${webserver_port}`,
			ws: true,
			router: function (req) {
				const site_name = req.headers.host.split(":")[0]
				return `http://${site_name}:${webserver_port}`
			},
		},
	}
}

function getCommonSiteConfig() {
	let currentDir = path.resolve(".")
	while (currentDir !== "/") {
		if (fs.existsSync(path.join(currentDir, "sites")) && fs.existsSync(path.join(currentDir, "apps"))) {
			const configPath = path.join(currentDir, "sites", "common_site_config.json")
			if (fs.existsSync(configPath)) {
				return JSON.parse(fs.readFileSync(configPath))
			}
			return null
		}
		currentDir = path.resolve(currentDir, "..")
	}
	return null
}
