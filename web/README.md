# web

Vite + React + TypeScript. "Night Watch" design: Tailwind v4 (`@tailwindcss/vite`, tokens in
the `@theme` block of `src/index.css`), self-hosted fonts via `@fontsource` (Instrument Serif,
Inter Variable, JetBrains Mono), lucide-react icons, `motion` animations (all honour
`prefers-reduced-motion`), react-leaflet on Esri's Dark Gray Canvas.

```bash
npm ci
npm run dev        # http://localhost:5173, mock data unless VITE_API_URL is set
npm run lint && npm test && npm run build
```

- **API**: `VITE_API_URL` is the `PpbApi.ApiUrl` stack output. Unset, the app reads
  `public/mock/*.json` (no backend needed). `VITE_DEMO_CHAT_ID` / `VITE_DEMO_HOTEL_EMAIL` prefill
  the setup form; they end up in the public bundle, so leave them empty in shared builds.
- **Countdown**: `VITE_TICK_ANCHOR` (a time the 30-minute collector schedule fires from) and
  `VITE_TICK_ENABLED` drive "next check in mm:ss"; `scripts/deploy_web.sh` reads both from the
  `PpbCollector` schedule. Unset, it counts to the next :00/:30.
- **Basemap**: CARTO's `dark_all` tiles now return an "API KEY REQUIRED" watermark, so the map
  uses Esri's Dark Gray Canvas (no key) at 62% opacity over the night background, whole zoom
  levels only (fractional zoom leaves hairline gaps between tiles).
- **Generated data**: `src/data/corridor.json`, `src/data/coverage.json` (the corridors and the
  places recognised on each stretch, shown in the "Where Pahadi Plan B watches" panel, on the
  not-covered card and on Home; a second corridor in `CORRIDORS` becomes its own group) and
  `public/mock/*.json` come from
  `python scripts/export_web_data.py` (a test fails if they drift from `shared/`).
- **Pages**: `/` home, `/new` setup wizard (Paste → Review → Watch; `/setup` redirects),
  `/trip/:id` dashboard (one screen at 1280×720: map, days, agent timeline, Telegram preview,
  replay button). Dashboard and setup are lazy-loaded.
- **Deploy**: `scripts/deploy_web.sh` (Amplify Hosting, manual deployment). Screenshots:
  `python scripts/screenshots.py --url <amplify url> [--create]` (reset the demo trip first for
  the empty state; the replay sends a real Telegram alert).
