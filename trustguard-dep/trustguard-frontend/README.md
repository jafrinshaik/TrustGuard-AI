# TrustGuard Frontend

Dark, animated React (Vite) frontend for the TrustGuard AI backend.

## Run it
1. Start the backend (in the `trustguard` folder): `uvicorn main:app --reload`
   Its `.env` must allow this app's origin: `FRONTEND_URL=http://localhost:3000` (the default).
2. In this folder:
   ```
   npm install
   npm run dev
   ```
3. Open http://localhost:3000

The API address is set in `.env` (`VITE_API_URL`, default `http://127.0.0.1:8000`). Copy `.env.example` to `.env` to change it.

## Pages and the endpoints they use
| Page | What it does | Endpoints |
|---|---|---|
| Overview | Live claim-vs-record demo, database counts, AI status | `GET /api/health` |
| Cases | Filter, search, "Analyse all cases" | `GET /api/cases`, `POST /api/analyze` |
| Case detail | Customer, trusted records, analysis, what-if simulator | `GET /api/cases/{id}`, `POST /api/analyze`, `POST /api/simulate` |
| Analyze | Pick a customer, write any message | `POST /api/analyze` |
| History | Decision log, distribution, paging | `GET /api/history` |
| Pipeline | Explained stages, auto-play walkthrough, trace of a real run, decision rules, forgery demo | `GET /api/cases`, `POST /api/analyze` |
| Records | Policies, approver register, per-customer transactions and exceptions | `GET /api/cases`, `GET /api/cases/{id}` |
| Admin | Add customers, transactions, policies, approvers, exceptions | `POST /api/admin/records` (Bearer key) |

## Animation notes
- Page transitions bloom open from the click point (clip-path circle plus a petal ring); keyboard navigation blooms from the focused control.
- The background is a drifting evidence graph with verification pulses that reacts to the cursor, over slow aurora blobs.
- Everything respects `prefers-reduced-motion`.
- Avoid `layoutId` or nested `AnimatePresence` inside routed pages: they stall the page exit transition.

`npm run build` makes a production build in `dist/`.
