# TruthLens Frontend

TruthLens is a multimodal digital forensic investigation workstation for examining media authenticity indicators, evidence integrity, and explainable forensic reporting.

**Tagline:** See beyond the image. Verify what is real.

---

## Project Structure

```
frontend/           ← This directory (Vite + React 19 + Tailwind 4)
backend/            ← FastAPI forensic engine (Python)
render.yaml         ← Render deployment for the backend
```

## Prerequisites

- Node.js 18+
- The TruthLens backend running (locally or on Render)

## Run Locally

```bash
npm install
cp .env.example .env        # then edit .env with your values
npm run dev                  # starts Vite dev server on :3000
```

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `VITE_API_BASE_URL` | Yes | Full URL of the TruthLens FastAPI backend |
| `VITE_ALLOWED_API_ORIGINS` | Prod only | Comma-separated HTTPS origins approved to receive authenticated requests |

**Development default:** `http://localhost:8000`
**Production (Render):** `https://truthlens-backend-rtwg.onrender.com`

Firebase client configuration is loaded from `firebase-applet-config.json` at the frontend root.
**Never** add Firebase Admin or service-account credentials here.

## Commands

```bash
npm run dev      # Vite dev server (port 3000, with /api and /health proxy to :8000)
npm run lint     # TypeScript type-check (tsc --noEmit)
npm run test     # Node test runner (services + context tests)
npm run build    # Production build → dist/
npm run preview  # Preview production build
```

## Authenticated Forensic API

The frontend sends a Firebase ID token and uploaded evidence only to the configured forensic API origin.

- In **development**, `http://localhost` and loopback origins are permitted.
- In **production**, `VITE_API_BASE_URL` must be an HTTPS URL. Set `VITE_ALLOWED_API_ORIGINS` to a comma-separated list of additional approved HTTPS origins.
- Production HTTP URLs are rejected automatically.
- Configure the corresponding `CORS_ORIGINS` in the backend to include your deployed frontend URL.

## Deployment (Vercel)

The root of the Vercel project must be set to `frontend/`.

Build-time environment variables to configure in Vercel project settings:
- `VITE_API_BASE_URL` → `https://truthlens-backend-rtwg.onrender.com`
- `VITE_ALLOWED_API_ORIGINS` → `https://truthlens-backend-rtwg.onrender.com`

`vercel.json` at the frontend root rewrites all routes to `index.html` for SPA routing.

## Firebase Configuration

Firebase client config lives in `firebase-applet-config.json` (frontend root).
It is imported at build time by `src/firebase.ts`.
The file is committed to the repository — it contains only public client-side Firebase config.
**Never** place Firebase Admin credentials or `serviceAccountKey.json` in the frontend.
