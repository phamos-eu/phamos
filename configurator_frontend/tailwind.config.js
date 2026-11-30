import frappeUIPreset from "frappe-ui/src/tailwind/preset"
import { makeConfig } from "../spa_shared/tailwind.shared.js"

// Only the configurator's own files: the page is public and should stay small (#2246).
const config = makeConfig(frappeUIPreset)
config.content = [
	"./index.html",
	"./src/**/*.{vue,js}",
	"../spa_shared/configurator/**/*.{vue,js}",
	"./node_modules/frappe-ui/src/components/{Button,Dialog,FeatherIcon,LoadingIndicator}*.vue",
	"./node_modules/frappe-ui/src/components/Button/*.vue",
]
export default config
