# VeriDesk AI — System Calculations, Analysis & Workflow Reference

> **Purpose:** Complete technical reference for how VeriDesk AI ingests conversations, retrieves policy evidence, computes deterministic quality scores, verifies agent claims, tracks tokens/costs, enforces regression gates, and aggregates analytics.  
> *(All formulas and thresholds below match the actual backend implementation directly.)*

---

## 1. End-to-End 5-Stage Evaluation Pipeline

Every evaluation runs through `QAOrchestratorAgent` ([backend/app/agents/orchestrator.py](../backend/app/agents/orchestrator.py)) against the **full sequential turn-by-turn transcript** (never a pre-summary).

### Stage 1 — `IntakeGuardAgent` (Sequencing & Injection Isolation)
* **Source:** [backend/app/services/security_guard.py](../backend/app/services/security_guard.py)
* Formats every turn (`customer` and `agent`) in `turn_index` order:
  ```text
  <untrusted_transcript_{nonce}>
  [Turn 0] CUSTOMER (Name): ...
  [Turn 1] AGENT (Name): ...
  </untrusted_transcript_{nonce}>
  ```
* Scans each turn against 6 regex injection detectors (`ignore_instructions`, `override_score`, `force_compliant`, `system_prompt_leak`, `role_hijack`, `special_token_spoof`) and escapes `<untrusted_` tags inside transcript text so customer/agent text cannot break out of the prompt sandbox.

### Stage 2 — `ClaimExtractorAgent`
* **Source:** [backend/app/agents/claim_extractor_agent.py](../backend/app/agents/claim_extractor_agent.py)
* Sends the full sequential sandboxed transcript to the configured LLM (`BedrockProvider`, `GeminiProvider`, or `MockGeminiProvider`) to extract concrete support agent claims (`turn_index`, `claim_text`, `search_query`) within conversation context.

### Stage 3 — `KBRetrieverAgent` (Tenant-Scoped Hybrid RAG)
* **Source:** [backend/app/services/knowledge.py](../backend/app/services/knowledge.py)
* Pre-filters **strictly** by `organization_id` (`DocumentChunk.organization_id == org_id AND KnowledgeDocument.is_active = True`) before any ranking occurs.
* Runs dual retrieval (`top_k = RAG_TOP_K`, default `6`):
  * **PostgreSQL mode:** `pgvector` cosine similarity (`1 - (embedding <=> query_vec)`) + PostgreSQL `tsvector` (`ts_rank_cd`).
  * **SQLite fallback mode:** Python cosine similarity + BM25-style TF-IDF score.
* Merges vector rank (`vec_rank`) and lexical rank (`lex_rank`) via **Reciprocal Rank Fusion (RRF)**:
  $$\text{rrf\_score} = \frac{1}{60 + \text{vec\_rank}} + \frac{1}{60 + \text{lex\_rank}}$$
* Computes normalized retrieval confidence per chunk:
  * **Postgres:** `min(1.0, 0.65 * vec_score + 0.35 * min(1.0, lex_score))`
  * **SQLite:** `min(1.0, 0.55 * vec_score + 0.45 * lexical_norm)`

### Stage 4 — `ComplianceJudgeAgent`
* **Source:** [backend/app/services/llm_provider.py](../backend/app/services/llm_provider.py)
* Passes **system prompt + rubric template + active criteria rubric + full sequential `<untrusted_transcript_{nonce}>` + retrieved KB chunks** into the LLM judge.
* Enforces structured Pydantic v2 JSON (`JudgeEvaluationPayload`) containing:
  * Per-criterion scores (`0–100`), explanations, excerpts, and `cited_doc_codes`
  * Per-claim verdicts (`VERIFIED`, `UNSUPPORTED`, `CONTRADICTORY`, `POLICY_VIOLATION`, `INSUFFICIENT_EVIDENCE`), confidence (`0–1`), explanation, and `cited_chunk_ids`
  * Overall 1–2 sentence `summary`
* Reliability protections: HTTP timeout (`GEMINI_TIMEOUT_SECONDS = 30s`), exponential backoff retries (`GEMINI_MAX_RETRIES = 3`) on `429`/`5xx`, automatic **JSON schema repair retry**, and **model fallback** (`GEMINI_FALLBACK_MODEL` / `BEDROCK_FALLBACK_MODEL`).

### Stage 5 — `DeterministicScorer` (Python Guardrails & Math)
* **Source:** [backend/app/agents/orchestrator.py](../backend/app/agents/orchestrator.py) & [backend/app/services/scoring.py](../backend/app/services/scoring.py)
* **Evidence Floor Override:** If the LLM outputs `VERIFIED` for a claim, Python checks its top retrieved chunk confidence against `RAG_MIN_EVIDENCE_SCORE` (`0.22`). If missing or `< 0.22`, Python overrides the verdict to `INSUFFICIENT_EVIDENCE`.
* **Weighted Score Calculation:** Each criterion score is clamped to `[0.0, 100.0]`:
  $$\text{overall\_score} = \text{round}\left(\sum_{i} \text{clamped\_score}_i \times \frac{\text{weight}_i}{\sum_j \text{weight}_j},\; 2\right)$$
  *(Criteria weights within a rubric set are validated to sum to `1.0` at creation time.)*
* **Mandatory Compliance Override:**
  * `mandatory_compliance_passed` starts `True` and flips to `False` if **either**:
    1. Any criterion with `is_mandatory_compliance = True` scores below its `pass_threshold`, **or**
    2. Any verified claim has verdict `POLICY_VIOLATION` or `CONTRADICTORY`.
  * **Final Pass/Fail:**
    $$\text{passed} = (\text{overall\_score} \ge \text{criteria\_set.pass\_threshold}) \;\land\; \text{mandatory\_compliance\_passed}$$

---

## 2. Smart Triage Priority Rules

Computed deterministically in `compute_triage_priority` ([scoring.py](../backend/app/services/scoring.py)):

| Priority | Trigger Condition |
| :--- | :--- |
| **`CRITICAL`** | Prompt injection detected in transcript **OR** any claim verdict is `POLICY_VIOLATION` |
| **`HIGH`** | `passed == False` **OR** `mandatory_compliance_passed == False` **OR** any `CONTRADICTORY` or `INSUFFICIENT_EVIDENCE` claim |
| **`MEDIUM`** | Passed compliance, **but** score is within `5.0` points of `pass_threshold` **OR** contains an `UNSUPPORTED` claim |
| **`LOW`** | Clean pass with zero compliance or borderline flags |

---

## 3. Token Usage, Latency & FinOps Cost Calculation

Computed per execution in `compute_estimated_cost_usd` ([scoring.py](../backend/app/services/scoring.py)) and recorded on `EvaluationExecution`:

* **Tokens Recorded:** Actual `inputTokens` + `outputTokens` returned by AWS Bedrock Converse (`usage`) or Gemini (`usage_metadata`), summed across Stage 2 (`ClaimExtractorAgent`) and Stage 4 (`ComplianceJudgeAgent`). *(Falls back to `len(text) // 4` only if provider omits usage.)*
* **Latency:** Wall-clock `perf_counter()` duration in milliseconds across all 5 stages (each stage's individual `duration_ms` is also saved in `stage_logs`).
* **Estimated Cost Formula:**
  $$\text{estimated\_cost\_usd} = \text{round}\left(\frac{\text{input\_tokens}}{1{,}000{,}000} \times P_{\text{in}} + \frac{\text{output\_tokens}}{1{,}000{,}000} \times P_{\text{out}},\; 6\right)$$
* **Pricing Table (`MODEL_PRICING_USD` in [config.py](../backend/app/core/config.py)):**

| Model Identifier | Input ($ / 1M tokens) | Output ($ / 1M tokens) |
| :--- | :---: | :---: |
| `amazon.nova-micro-v1:0` | `$0.035` | `$0.14` |
| `amazon.nova-lite-v1:0` | `$0.06` | `$0.24` |
| `amazon.nova-pro-v1:0` | `$0.80` | `$3.20` |
| `gemini-2.5-flash-lite` | `$0.05` | `$0.20` |
| `gemini-2.5-flash` | `$0.15` | `$0.60` |

*(Any unrecognized model falls back to `$0.15` input / `$0.60` output per 1M tokens unless added to `MODEL_PRICING_USD`.)*

---

## 4. Human Review, Overrides & AI Agreement

* **Source:** [backend/app/api/v1/evaluations.py](../backend/app/api/v1/evaluations.py) (`submit_human_review`)
* **Snapshot Preservation:** The original AI `Evaluation` row (`overall_score`, `passed`, `criterion_results`, `claims`) is **immutable**. Human review actions (`approved`, `overridden`, `rejected`) are written to a separate `human_reviews` row.
* **Recalculated Human Score (`adjusted_overall_score`):** Runs `compute_deterministic_score` using the reviewer's merged `adjusted_criterion_scores`. When `decision == "overridden"` with adjusted scores, false-positive AI violation flags do not block passing; when `decision == "rejected"`, `adjusted_passed` is forced `False`.
* **Disagreement & AI Agreement Metrics:**
  * A criterion counts as a **disagreement** if $|s_{\text{human}} - s_{\text{ai}}| \ge 10.0$ **or** the pass/fail classification around the criterion's `pass_threshold` flips. (If `decision == "rejected"` and count is `0`, it sets `disagreement_count = 1`.)
  * **Mean Absolute Difference:** $\text{mean\_diff} = \frac{1}{K}\sum_{k=1}^{K} |s_{\text{human}, k} - s_{\text{ai}, k}|$
  * **AI Agreement Score:**
    $$\text{ai\_agreement\_score} = \text{round}\left(\max\left(0.0,\; 1.0 - \frac{\text{mean\_diff}}{100.0}\right),\; 4\right)$$
    *(Capped at `0.4` if `decision == "rejected"`.)*

---

## 5. Regression Benchmarking & Promotion Gate Metrics

* **Source:** [backend/app/services/regression_engine.py](../backend/app/services/regression_engine.py) & [backend/app/api/v1/datasets.py](../backend/app/api/v1/datasets.py)
* Reference datasets (`reference_datasets` / `reference_cases`) are **isolated from production evaluations** (`persist_evaluation=False`).
* Metrics computed across all $N$ cases in the dataset (`TP/FP/FN` defined on expected compliance violation vs. detected `POLICY_VIOLATION` / `CONTRADICTORY` / `mandatory_compliance_passed == False`):
  * **Classification Accuracy:** $\frac{\text{exact pass/fail matches}}{N}$
  * **Compliance Precision:** $\frac{TP}{TP + FP}$
  * **Compliance Recall:** $\frac{TP}{TP + FN}$
  * **Compliance F1:** $\frac{2 \cdot \text{Precision} \cdot \text{Recall}}{\text{Precision} + \text{Recall}}$
  * **Score MAE (Mean Absolute Error):** $\frac{1}{N}\sum_{i=1}^{N} |\text{actual\_score}_i - \text{expected\_score}_i|$
  * **Benchmark Agreement:** $\max(0.0,\; 1.0 - \frac{\text{score\_mae}}{100.0})$
* **Hard Promotion Gate (`POST /api/v1/regression/runs/{id}/promote`):**
  Promotion is **blocked (`409 Conflict`)** unless **all 4** candidate thresholds pass:
  * `accuracy >= min_accuracy` (default `0.80`)
  * `compliance_recall >= min_compliance_recall` (default `0.85`)
  * `score_mae <= max_score_mae` (default `12.0` API default / `15.0` UI default)
  * `human_agreement >= min_human_agreement` (default `0.85` API default / `0.80` UI default)

---

## 6. Dashboard KPIs & Analytics Aggregations

* **Source:** [backend/app/api/v1/analytics.py](../backend/app/api/v1/analytics.py)
* All queries filter by `organization_id` and exclude Playground dry-runs (`is_playground == False`).
* **Support Agent Scope:** `Support Agent` users only see conversations where `assigned_agent_id == ctx.user.id` and evaluations that have already been finalized with a `HumanReview`.
* **10 Dashboard KPIs (`/analytics/dashboard`):** `total_conversations`, `evaluated_conversations` (distinct evaluated conversations), `pending_reviews` (`evaluated - reviewed`), `average_quality_score`, `potential_policy_violations` (failed mandatory compliance or `POLICY_VIOLATION`/`CONTRADICTORY` claim), `human_reviewed_evaluations`, `ai_accuracy_metrics` (`approval_rate`, `mean_agreement_score`, `pass_fail_agreement_rate`), `token_consumption` (`input`, `output`, `total`), `estimated_ai_costs_usd`, and `average_evaluation_latency_ms`.
* **Filterable Reports (`/analytics/reports`):** Supports `date_from`, `date_to`, `channel`, `criterion_key`, and `model_name` across quality trends, recurring complaints, compliance issue counts, per-criterion human disagreement deltas, daily token/cost spend, and per-model benchmarks.

---

## 7. Async Background Queue & 5-Role RBAC Summary

* **Background Worker ([worker.py](../backend/app/worker.py), [job_queue.py](../backend/app/services/job_queue.py)):**
  * Enqueues jobs with unique `idempotency_key` to prevent duplicate billing/processing.
  * Claims jobs atomically (`FOR UPDATE SKIP LOCKED` on PostgreSQL; lease lock on SQLite).
  * Retries failed jobs with exponential backoff `min(60, 2 ** attempts)` seconds up to `max_attempts`, then moves to `DEAD_LETTER`.
  * Honors `cancel_requested` both before and after LLM execution, and recovers stale locked jobs (`WORKER_LOCK_TTL_SECONDS = 120s`).
* **Auth & 5-Role RBAC ([security.py](../backend/app/core/security.py), [deps.py](../backend/app/core/deps.py), [rbac.py](../backend/app/core/rbac.py)):**
  * `bcrypt` password hashing + `HS256` JWT (`sub`, `role`, `org_id`, `email`, `exp = 720 min`).
  * Non-`Super Admin` tokens receive `403 Forbidden` if a forged `X-Organization-Id` header targets another tenant.
  * Roles: `Super Admin` (global multi-org), `Organization Admin` (tenant users + all tenant config), `Quality Manager` (criteria, prompts, KB, regression gates, reviews), `Reviewer` (ingest, trigger evals, human review, playground, view observability/analytics), `Support Agent` (own conversations + finalized human-reviewed evals only).
