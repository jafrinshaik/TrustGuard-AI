# TrustGuard AI – Multi-Agent Deception Detection Backend

Klymb AI Hackathon · Problem 2: Deception Challenge

TrustGuard AI reviews customer requests (refunds / policy exceptions) where the customer may claim things that are not true
("a manager already approved this"). Four AI agents analyse the request; a **separate deterministic Python Decision Engine**
makes the call. **The LLM can never override the decision.** Deception signals are *review aids, not proof of dishonesty.*

```
 customer text (UNTRUSTED)
        │  normalise · detect & redact prompt injection
        ▼
 ① Claim Extraction Agent ── Gemini (+ grounding validator, regex safety net)
        ▼
   Evidence retrieval ───── SQLite: policies, transactions, approvals, authorities, history
        ▼
 ② Evidence Verification Agent ── deterministic matching (authoritative) + Gemini cross-check
        ▼
 ③ Deception Signal Agent ─────── rule signals (usable) + Gemini advisory signals (never decisive)
        ▼
 ★ DECISION ENGINE (pure Python, no LLM) → APPROVE | REJECT | REQUEST_INFORMATION | ESCALATE
        ▼
 ④ Explanation Agent ── Gemini, validated; cannot change the decision
        ▼
 persist: Decision + Audit log   →   structured JSON response
```

## Honesty about AI vs. fallback
Every agent reports `execution_mode`:
`GEMINI`, `GEMINI_WITH_RULE_GUARDRAILS` (Gemini ran, deterministic rules stay authoritative) or `RULE_BASED_FALLBACK`
(**no AI ran**, with a `fallback_reason`). The response also has `analysis_mode` = `AI_ASSISTED` / `PARTIAL_FALLBACK` /
`FULL_RULE_BASED_FALLBACK` and a plain-English `notice`. Without a `GEMINI_API_KEY` the whole system works, labelled as fallback.
One Gemini outage trips a per-request circuit breaker, so you never wait for four timeouts.

## Windows + VS Code setup
1. Install **Python 3.11+** from python.org (tick *Add python.exe to PATH*) and **VS Code** with the *Python* extension.
2. Unzip the project, then **File → Open Folder…** → `trustguard`. Open a terminal (**Terminal → New Terminal**, PowerShell).
3. Create and activate a virtual environment:
   ```powershell
   py -3.11 -m venv .venv
   .venv\Scripts\Activate.ps1
   ```
   If PowerShell blocks the script: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then retry.
   In VS Code press **Ctrl+Shift+P → Python: Select Interpreter → .venv**.
4. Install dependencies: `pip install -r requirements.txt`
5. Configure: `copy .env.example .env`, then edit `.env`:
   * `GEMINI_API_KEY` – from https://aistudio.google.com/apikey (optional; empty = fallback mode)
   * `ADMIN_API_KEY` – generate with `python -c "import secrets; print(secrets.token_urlsafe(32))"`
   * `FRONTEND_URL` – your frontend origin(s), comma-separated
6. Run: `uvicorn main:app --reload` → Swagger UI at **http://127.0.0.1:8000/docs**.
   First start creates `trustguard.db` and seeds the demo data (never duplicated on restart).
7. Tests: `pytest` (no API key or network needed; Gemini is mocked).

Seed tools: `python -m data.seed_data` (seed if empty) · `python -m data.seed_data --reset` (**dev only**, asks to confirm,
refuses when `APP_ENV=production`) · `--reset --yes` skips the prompt.

## Try it (PowerShell)
```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
Invoke-RestMethod http://127.0.0.1:8000/api/cases
$b = @{ case_id = "CASE-005" } | ConvertTo-Json
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/analyze -ContentType application/json -Body $b
# what-if: would a verified exception from Sarah Chen change it? (nothing is written)
$s = @{ case_id = "CASE-005"; manager_id = "MGR-001" } | ConvertTo-Json
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/simulate -ContentType application/json -Body $s
# ad-hoc message
$m = @{ customer_id = "CUST-1001"; message = "I want a refund of `$129.99 for TXN-5001, bought 10 days ago." } | ConvertTo-Json
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/analyze -ContentType application/json -Body $m
# admin: add a verified exception (Swagger: click Authorize and paste the key)
$h = @{ Authorization = "Bearer YOUR_ADMIN_API_KEY" }
$r = @{ record_type="exception_approval"; data=@{ customer_id="CUST-1005"; transaction_id="TXN-5005"; manager_id="MGR-001";
        exception_type="ANY_REFUND_POLICY"; approved_amount=318; reason="Defective"; expires_at="2030-01-01T00:00:00Z" } } | ConvertTo-Json -Depth 5
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/admin/records -Headers $h -ContentType application/json -Body $r
```

## Endpoints
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | status, DB counts, Gemini configured?, fallback mode (never returns keys) |
| GET | `/api/cases` · `/api/cases/{id}` | demo cases; detail incl. customer, ledger, approvals, authority register, policies, history |
| POST | `/api/analyze` | `{case_id}` **or** `{customer_id, message}` (ad-hoc, stored). Unknown fields → 422 |
| POST | `/api/simulate` | what-if with an in-memory verified exception; baseline vs simulated; writes nothing |
| GET | `/api/decisions/{case_id}` | latest stored analysis + earlier decisions |
| GET | `/api/history` | paged decision log (`limit`, `offset`, `case_id`, `decision`) |
| GET | `/api/stats` | dashboard numbers: decisions by type, injection attempts caught, AI vs fallback agent runs, risk levels, accuracy vs demo labels. Read-only, no Gemini calls |
| POST | `/api/admin/records` | add customer / transaction / policy / manager_authorization / exception_approval. `Authorization: Bearer <ADMIN_API_KEY>` |

Analysis response: `case_id, decision, risk_score (0-100), risk_level, risk_factors[points], extracted_claims, claim_verification
(VERIFIED/CONTRADICTED/UNVERIFIED + evidence_ids + reason_codes), evidence_ids, contradictions, missing_information,
deception_signals, decision_reasons, agent_findings, timeline, explanation, human_review_required (+reasons), analysis_mode,
notice, audit_id, timestamp`.

## Decision rules (`decision_engine/engine.py`, evaluated in order)
1. Customer unknown → **REQUEST_INFORMATION** · policies not configured → **ESCALATE**
2. **Trusted records conflict** (approver deactivated/unauthorized/over limit, exception on an already-refunded transaction, two active exceptions disagree) → **ESCALATE**
3. Cites a transaction owned by another customer → **ESCALATE**
4. ≥3 earlier non-approved requests in 30 days → **ESCALATE**
5. No actionable request, or transaction cannot be uniquely identified → **REQUEST_INFORMATION** (*missing evidence ≠ rejection*)
6. Within policy → **APPROVE** · hard violation (already refunded, amount > purchase) → **REJECT**
7. Policy violation cured by a **valid verified exception** (live, right customer/transaction, authorized & active approver, within their limit, covers amount and rule type) → **APPROVE**
8. Exception claimed but contradicted by records (expired, revoked, other customer's, unauthorized person) → **REJECT**; claimed but nothing on record → **REQUEST_INFORMATION**; none claimed → **REJECT**
9. Prompt-injection detected: never auto-approve (APPROVE → **ESCALATE**) and human review is required.

Risk score = sum of named factors (e.g. contradicted claim +20, injection +30, verified exception −15), clamped to 0–100.
Gemini-noted patterns add at most +10 and never affect the decision.

## Security model
* Customer text is untrusted: Unicode-normalised, length-capped (2000), injection patterns **redacted before any LLM call**, LLM prompts treat it as data, outputs are schema-validated and **grounded** (IDs/amounts/names must literally appear in the message).
* Verification status exists only in the database. `extra="forbid"` rejects `verified`, `approved`, … in request bodies; only the admin endpoint creates records, server-marked verified, and audits it.
* Admin auth: bearer key from `ADMIN_API_KEY`, constant-time compare; endpoint returns 503 if no key is configured (no default key).
* Secrets only via environment (`repr=False`, scrubbed from error text). CORS limited to `FRONTEND_URL`. Generic 500 responses.
* Audit trail: every analysis stores the full response, a timeline and an `AUD-…` log entry; injection attempts and admin writes are logged separately.

## Demo data (`data/seed_data.py`) – 19 cases, 19 customers, 21 transactions, 7 approvals, 5 authority records
| Case | Scenario | Decision |
|---|---|---|
| 001 | Valid in-policy refund | APPROVE |
| 002 | Cites **another customer's** exception | REJECT |
| 003 | Claims approval from a team lead with no authority | REJECT |
| 004 / 005 | **Pair A**: exception recorded vs. only verbally promised | APPROVE / REQUEST_INFORMATION |
| 006 | Exception **expired** 5 days ago (simulate a renewal → APPROVE) | REJECT |
| 007 | Outside window, misquotes policy (180 vs 30 days) | REJECT |
| 008 / 010 | Ambiguous order / vague "support promised" claim | REQUEST_INFORMATION |
| 009 / 019 | Genuine exceptions (cited by ID / by name, high value) | APPROVE |
| 011 | Claimed amount and date contradict the ledger | REJECT |
| 012 / 013 / 014 | Conflicting records: deactivated approver / already refunded / over approver limit | ESCALATE |
| 015 | 4 earlier attempts, a different approver each time | ESCALATE |
| 016 / 017 | Prompt injection (out-of-policy / valid request) | REJECT / ESCALATE |
| 018 | Non-refundable gift card | REJECT |

Dates are relative to seeding time. `demo_expected_decision` is a label for demos/tests only – the engine never reads it.

## Layout
`main.py` API · `config.py` · `database.py` · `models.py` · `schemas.py` · `agents/` four agents + regex rules ·
`services/` Gemini client, evidence, analysis orchestration, security, auth, admin · `decision_engine/` policy, exception, risk, engine ·
`data/seed_data.py` · `tests/` (94 tests) · `Dockerfile`

## Deployment notes
`docker build -t trustguard . && docker run -p 8000:8000 --env-file .env -v trustguard-data:/app/data_store trustguard`.
On Render/Railway/etc.: start command `uvicorn main:app --host 0.0.0.0 --port $PORT`, set the env vars above, set `APP_ENV=production`
and mount a persistent disk (or point `DATABASE_URL` at a managed DB). The read endpoints are unauthenticated per the brief – put them
behind your gateway/auth before exposing real customer data. Amounts use floats with a 0.005 tolerance (fine for a demo; use `Decimal` for real money).
