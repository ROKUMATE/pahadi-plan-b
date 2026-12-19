# web

Vite + React + TypeScript, CSS modules, react-leaflet (OpenStreetMap tiles).

```bash
npm ci
npm run dev        # http://localhost:5173, mock data unless VITE_API_URL is set
npm run lint && npm test && npm run build
```

- **API**: `VITE_API_URL` is the `PpbApi.ApiUrl` stack output. Unset, the app reads
  `public/mock/*.json` (no backend needed). `VITE_DEMO_CHAT_ID` / `VITE_DEMO_HOTEL_EMAIL` prefill
  the setup form; they end up in the public bundle, so leave them empty in shared builds.
- **Generated data**: `src/data/corridor.json` and `public/mock/*.json` come from
  `python scripts/export_web_data.py` (a test fails if they drift from `shared/`).
- **Pages**: `/` home, `/setup` itinerary parser, `/trip/:id` dashboard (map, days, agent
  activity timeline, replay button).
- **Deploy**: `scripts/deploy_web.sh` (Amplify Hosting, manual deployment).
