# ProDoc Frontend

Next.js 16 (App Router) + React 19 + TypeScript + Tailwind CSS v4 + React Flow (`@xyflow/react`) UI for ProDoc.

## Dev

```bash
npm install
npm run dev        # http://localhost:3000
npm run build      # production build
npm start          # serve the production build
npm run lint
```

The backend must be running (default `http://localhost:8000`, e.g. `uvicorn prodoc.main:app` in `../backend`).

## Configuration

| Env var          | Default                 | Purpose                                                                    |
| ---------------- | ----------------------- | -------------------------------------------------------------------------- |
| `PRODOC_API_URL` | `http://localhost:8000` | FastAPI backend that `/api/*` and `/health` are proxied to (`next.config.ts` rewrites) |

Rewrites are resolved when `next dev` / `next build` starts, so set `PRODOC_API_URL` then
(for `next start`, set it at build time):

```bash
PRODOC_API_URL=http://api.internal:8000 npm run build && npm start
```

The browser only talks to same-origin `/api/v1/*`. The workspace (`X-Workspace-Id` header) can be
switched in the sidebar footer and is stored in `localStorage`. Preview images and downloads are
fetched with that header and shown/saved via blob URLs.

## Layout

- `src/lib/api.ts` typed API client (mirrors the backend contract)
- `src/lib/hooks.ts` `useApi` (fetch + conditional polling), `useBlobUrl`
- `src/app/*` screens: Overview `/`, Documents `/documents`, Document workspace `/documents/[id]`
  (pages, or a player + transcript for audio/video), Collections `/collections[/id]`, Jobs `/jobs`,
  processing modules `/modules/{ocr,pii,translation,vision,media,conversion}`, Studio `/studio`,
  Templates `/templates`, Connections `/connections`, Artifacts `/artifacts`, Engines `/engines`,
  Models & providers `/integrations`, API & keys `/developers` (`/docs` and `/openapi.json` are proxied too)
- Design tokens live in `src/app/globals.css` (`@theme`): aluminium ground, white surfaces, ink text,
  hairlines and a single signal-orange accent. Tailwind's default palette is removed on purpose.
- `src/components/ui/*` primitives: Button/Segmented, Panel/Readout/Bars/Facts, Chip/Status, form controls, Tabs, Dialog, Table
