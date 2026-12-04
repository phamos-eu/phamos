// The configurator (#2246): a guest page, no cockpit shell, no realtime. Boot: phamos/www/configurator.py.
import "./main.css"

import { syncThemeFromMediaPreference } from "@spa/theme.js"
import { i18n } from "@spa/utils/i18n.js"
import { createApp } from "vue"
import App from "./App.vue"

syncThemeFromMediaPreference()

const app = createApp(App)
app.use(i18n)
app.mount("#app")
