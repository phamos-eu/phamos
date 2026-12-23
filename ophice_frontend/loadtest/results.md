# Ophice load test results (#2430)

One row per run of `ophice_frontend/loadtest/run.sh "<note>"`, before and after every ophice v2 change.

**Budget** (#2421 Decision 2): 200 people online, 500 areas, 50 boards; panning and zooming at **60 fps** on a 3-year-old laptop and a mid-range phone; map visible in **under 2 s**.

Columns:
- **Seed**: areas / chips / boards the seed made (boards: 0 until #2419 exists).
- **get_space**: server time (median of 5, in-process) and response size, seen by the load-test viewer.
- **Sent**: areas / chips in that `get_space` response.
- **get_people**: the same for the people list.
- **Moves/s**: moves made / realtime messages the server publishes for them / of those, how many reach one browser. Before #2432 one site-wide message per move reached every browser; since then one message goes to each map that shows the move.
- **Visible**: time from navigation until my chip is on the map, desktop (1440 × 900) / phone (375 × 812, 4× CPU throttling).
- **fps**: frames per second while panning / zooming, desktop and phone.
- **Zoomed out** (from #2431): zoomed out as far as the map goes, its zoom and the fps while panning there, desktop / phone.

Measured on the PM's Mac (Apple M3, headless Chrome), against `dev.localhost`. Realtime does not reach browsers on this bench (socket.io can't resolve `dev.localhost`), so the browser draws the chips where they stood at load; moves are counted on the server. Headless Chrome is not tied to a 60 Hz screen, so fps can read above 60; two runs of the same code differ by up to about 20 % (see the two baseline rows).

| Date | Commit | Seed | get_space | Sent (areas / chips) | get_people | Moves/s (made / sent / per browser) | Visible (desktop / phone) | fps desktop (pan / zoom) | fps phone (pan / zoom) | Zoomed out: zoom: pan fps (desktop / phone) | Note |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-21 | `e7408fb1` | 500 / 200 / 0 | 23.3 ms, 48.5 KB | 50 / 210 | 15.5 ms, 3 KB | 198.4 / 198.4 / 198.4 | 2 s / 2.9 s | 49.9 / 58.6 | 20 / 5.9 | — | baseline: develop before ophice v2; `get_space` sends at most 50 areas (`MAX_AREAS`) |
| 2026-12-21 | `e7408fb1` | 500 / 200 / 0 | 32.3 ms, 48.5 KB | 50 / 210 | 15.1 ms, 3 KB | 198.5 / 198.5 / 198.5 | 2.5 s / 3 s | 54.8 / 74.6 | 26.1 / 7.5 | — | baseline, second run |
| 2026-12-21 | `fac7ff91` | 500 / 200 / 0 | 19.1 ms, 48.5 KB | 50 / 210 | 12.6 ms, 3 KB | 198.2 / 198.2 / 198.2 | 2 s / 2.8 s | 57.6 / 32.3 | 25 / 7.2 | 100 %: 59.8 / 100 %: 16 | before #2431 (develop + load test) |
| 2026-12-21 | `8be88d8d` | 500 / 200 / 0 | 22.9 ms, 48.5 KB | 50 / 210 | 16.6 ms, 3 KB | 199.1 / 199.1 / 199.1 | 2.9 s / 2.9 s | 56.6 / 36.5 | 27.1 / 7.3 | 96 %: 60 / 21 %: 60 | after #2431 (zoom out, middle level) |
| 2026-12-21 | `8b0c1a78` | 500 / 200 / 0 | 20.3 ms, 27.6 KB | 32 / 109 | 15.5 ms, 3 KB | 198.3 / 99.1 / 99.1 | 1.8 s / 1.1 s | 56.6 / 74 | 41.9 / 15.7 | 96 %: 60 / 21 %: 60 | after #2432 (regions) |
| 2026-12-23 | `06786e93` | 500 / 200 / 0 | 26.3 ms, 37.4 KB | 48 / 67 | 8.6 ms, 0.3 KB | 198.6 / 57.2 / 57.2 | 2.1 s / 1 s | 53.1 / 60.4 | 34.3 / 12.7 | 96 %: 60 / 29 %: 60 | after #2432 search (place, far jump) |
