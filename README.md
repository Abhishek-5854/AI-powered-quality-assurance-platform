# VeriDesk AI — Customer Support Quality & Compliance Platform

Multi-tenant AI-powered QA & compliance auditing platform built with **FastAPI**, **React + TypeScript**, **PostgreSQL 16 + `pgvector`** (with a zero-install **SQLite + Python hybrid RAG** local dev fallback), and an explicit **Orchestrator + 4 Specialist Subagents** evaluation pipeline.

---

## Quick Start (Under 10 Commands)

### Option A — Local Zero-Install Dev (SQLite + Mock/Live AI)
```bash
git clone <your-repo-url>
cd AI-powered-quality-assurance-platform
cp .env.example .env
cd backend && python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head && python -m app.seed
uvicorn app.main:app --reload --port 8000
# In a second terminal: python -m app.worker
# In a third terminal: cd frontend && npm install && npm run dev
```
Open **http://localhost:5173** (API Swagger docs at **http://localhost:8000/docs**).

*(To use live AI: set `AI_PROVIDER_MODE=gemini` + `GEMINI_API_KEY=...`, OR `AI_PROVIDER_MODE=bedrock` + `AWS_BEARER_TOKEN_BEDROCK=...` in `.env`.)*

### Option B — Full Docker Stack (PostgreSQL 16 + `pgvector` + API + Worker + Frontend)
```bash
cp .env.example .env
docker compose up --build
```

---

## Demo Test Logins (Password: `DemoPass123!`)

| Role | Email | Organization Scope |
| :--- | :--- | :--- |
| **Super Admin** | `super@veridesk.ai` | Global (can switch across all 3 banks) |
| **Organization Admin** | `admin@aurelia.ai` | Aurelia Digital Bank |
| **Quality Manager** | `qm@aurelia.ai` | Aurelia Digital Bank |
| **Reviewer** | `reviewer1@aurelia.ai` | Aurelia Digital Bank |
| **Support Agent** | `maya.patel@aurelia.ai` | Aurelia Digital Bank (own reviewed evals only) |
| **Quality Manager (Tenant 2)** | `qm@vaultline.ai` | VaultLine Commercial Bank |
| **Quality Manager (Tenant 3)** | `qm@clearbridge.ai` | ClearBridge Cards & Lending |

---

## Architecture Overview

See [docs/architecture.md](docs/architecture.md) for the system diagram, [docs/calculations_and_workflow.md](docs/calculations_and_workflow.md) for exact scoring/RAG/cost/regression formulas, and [docs/evaluation_report.md](docs/evaluation_report.md) for the 20-scenario AI evaluation & regression gate results.

- **5-Role RBAC & Strict Multi-Tenancy:** Every endpoint resolves `TenantContext` from the JWT and rejects cross-org access (`403 Forbidden`). `Support Agent` users can only view conversations assigned to them and evaluations finalized with a `HumanReview`.
- **Agentic 5-Stage Pipeline (`QAOrchestratorAgent`):**
  1. `IntakeGuardAgent` — Scans for prompt injection inside transcripts and wraps turns in randomized nonce boundaries (`<untrusted_transcript_...>`).
  2. `ClaimExtractorAgent` — Extracts verifiable agent claims and search queries.
  3. `KBRetrieverAgent` — Executes tenant-scoped **Hybrid Search** (dense vector cosine + lexical `tsvector`/BM25 merged via Reciprocal Rank Fusion).
  4. `ComplianceJudgeAgent` — Structured JSON judge (`GeminiProvider`, `BedrockProvider`, or `MockGeminiProvider`) with timeout, backoff retries, JSON repair retry, and fallback model.
  5. `DeterministicScorer` — Enforces the `INSUFFICIENT_EVIDENCE` floor, calculates weighted scores deterministically in Python, and triggers mandatory compliance overrides.
- **Regression Gate Scenario (`gemini-2.5-flash` vs `gemini-2.5-flash-lite`):** Benchmark datasets remain isolated from production evaluations. When a cheaper candidate cuts cost by ~81.5% but drops policy violation recall from `100%` to `50%`, `POST /api/v1/regression/runs/{id}/promote` hard-blocks promotion (`409 Conflict`).

---

## Engineering Decisions (What We Chose, Skipped, and Why)

1. **PostgreSQL + `pgvector` + `tsvector` over a separate Vector DB (Qdrant/Pinecone):**
   Keeping embeddings and tenant metadata in one ACID Postgres table lets us enforce `WHERE organization_id = :org_id` inside the exact same retrieval query, preventing cross-tenant sync drift. We added a clean SQLite + Python cosine/BM25 fallback so the entire app runs without Docker installed locally.
2. **Custom `QAOrchestratorAgent` + Specialist Subagents over LangChain:**
   Every stage (security scan, claim extraction, hybrid RAG, structured judge, deterministic scorer) is explicit, typed Python with millisecond telemetry logged to `evaluation_executions`—easy to debug and explain line-by-line.
3. **Deterministic Application Math over LLM Arithmetic:**
   LLMs classify claims and assign raw criterion scores, while Python (`scoring.py`) computes weighted averages, mandatory compliance gates, and USD costs deterministically.
4. **DB-Backed Async Worker (`SKIP LOCKED` / Lease) over Celery + Redis:**
   Eliminates a Redis broker while providing transactional job creation, idempotency keys, exponential backoff retries, cancellation, and stale-heartbeat crash recovery. Swappable via `job_queue.py` if throughput scales to thousands of jobs/sec.
5. **What We Skipped (and Why):**
   Skipped live MCP server hosting, multi-model voting consensus, and `.pdf`/audio transcription to keep the ingestion, security, HITL review, observability, and regression gate layers thoroughly tested and reliable.

---

## Application Walkthrough & Screenshots

### 1. Multi-Role RBAC & Tenant Login (`/login`)
Authenticates users via `bcrypt` + `HS256` JWT across 5 roles (`Super Admin`, `Organization Admin`, `Quality Manager`, `Reviewer`, `Support Agent`) and 3 isolated synthetic bank tenants.

![Multi-Role Login](docs/screenshots/01_login_rbac.png)

### 2. Executive Quality & AI Reliability Dashboard (`/`)
Displays all 10 live KPIs—total/evaluated conversations, pending human reviews, average quality score, potential policy violations, human-reviewed evaluations, AI-vs-human agreement metrics, token consumption, estimated USD cost, and average evaluation latency—plus Quality Score Trends and the Smart Review Triage Queue.

![Dashboard KPIs](docs/screenshots/02_dashboard_kpis.png)

### 3. Multi-Format Conversation Ingestion (`/conversations`)
Supports importing JSON, CSV, and TXT transcripts across `phone`, `email`, and `chat` channels while preserving speaker roles, timestamps, and assigned support agents for single-click or async batch auditing.

![Conversations Ingestion](docs/screenshots/03_conversations_import.png)

### 4. Knowledge Base & Hybrid RAG Lab (`/knowledge`)
Indexes tenant-isolated policies, FAQs, product guides, and refund guidelines (`AUR-REF-001`, `AUR-POL-002`, etc.) using AWS Bedrock Titan V2 semantic embeddings + lexical BM25/tsvector merged via Reciprocal Rank Fusion (RRF).

![Knowledge Base & Hybrid RAG](docs/screenshots/04_knowledge_hybrid_rag.png)

### 5. Evaluations & Human Review Queue (`/evaluations`)
Lists AI evaluation verdicts alongside model identifiers (`amazon.nova-lite-v1:0`, `amazon.nova-micro-v1:0`), mandatory compliance failures, prompt-injection flags (`CRITICAL`), triage priority, and human review override status.

![Evaluations Queue](docs/screenshots/05_evaluations_queue.jpg)

### 6. Audit Split-View, Fact Verification & Human Override (`/evaluations/<id>`)
Shows turn-by-turn transcript context alongside individual agent claim verdicts (`CONTRADICTORY`, `UNSUPPORTED`, `POLICY_VIOLATION`, `VERIFIED`, `INSUFFICIENT_EVIDENCE`), exact cited bank policy excerpts, detected prompt-injection signals, and the Human Review form—preserving the original `AI Score (Immutable)` (`0 FAIL`) beside the reviewer override (`81.6 PASS`).

![Evaluation Split-View & Human Review](docs/screenshots/06_evaluation_split_view_review.jpg)

### 7. Reference Datasets & Regression Promotion Gate (`/regression`)
Evaluates isolated benchmark datasets (`VeriDesk 20-Scenario Banking Gold Suite`) across baseline vs. candidate models or prompt versions, surfacing cost-vs-safety trade-offs (`$0.112856` vs `$0.005219` — `95.4%` savings) while hard-blocking promotion (`409 Conflict`) whenever score deviation or compliance thresholds fail.

![Regression Promotion Gate](docs/screenshots/07_regression_promotion_gate.jpg)

### 8. Analytics & Compliance Reporting (`/analytics`)
Provides filterable trends across date range, channel, model, and evaluation criteria—breaking down common compliance issues, recurring customer complaints, per-criterion human review disagreement, and per-model cost/latency performance.

![Analytics & Reporting](docs/screenshots/08_analytics_reporting.jpg)

### 9. Model Comparison Playground (`/playground`)
Runs side-by-side live comparisons against the exact same 25-turn banking conversation (`DEMO-CLEAN-PASS-01`) across `amazon.nova-lite-v1:0` (`93.25 PASS`, `22,612` tokens, `$0.001971`, all claims `VERIFIED`) and cheaper `amazon.nova-micro-v1:0` (`14,760` tokens, `$0.000748`, flagging `INSUFFICIENT_EVIDENCE` where retrieval evidence wasn't linked cleanly) without polluting production metrics.

![Model Comparison Playground](docs/screenshots/09_model_comparison_playground.jpg)

### 10. Async Jobs & 5-Stage AI Observability (`/observability`)
Monitors DB-backed worker jobs (`COMPLETED 1/3` and retry recovery `2/3`), live Bedrock execution traces (`trace_id`, latency, token usage, FinOps USD cost), and the **5-Stage Subagent Waterfall** (`IntakeGuardAgent` → `ClaimExtractorAgent` → `KBRetrieverAgent` → `ComplianceJudgeAgent` → `DeterministicScorer`).

![Observability & Subagent Waterfall](docs/screenshots/10_observability_subagent_waterfall.jpg)
