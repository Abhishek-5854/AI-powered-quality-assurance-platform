# VeriDesk AI — System Architecture

```mermaid
flowchart TB
    subgraph Client["React 18 + TypeScript + Vite + Tailwind + Recharts"]
        UI_Dash["Dashboard (10 KPIs)"]
        UI_Conv["Conversations (Phone/Email/Chat + JSON/CSV/TXT Import)"]
        UI_Split["Human Review Split-View (Transcript <-> Policy Citation)"]
        UI_KB["Knowledge Base & Hybrid Search Lab"]
        UI_Play["Model Comparison Playground & Criteria/Prompt Studio"]
        UI_Reg["Reference Datasets & Regression Promotion Gate"]
        UI_Obs["Async Jobs & 5-Stage Subagent Waterfall"]
    end

    subgraph API["FastAPI Gateway (JWT + 5-Role RBAC + Tenant Isolation)"]
        Auth["Auth & TenantContext Guard"]
        Ingest["Ingestion Parsers (JSON/CSV/TXT & MD/TXT KB)"]
        Review["Evaluations, Human Review & Playground API"]
        Reg["Datasets & Hard Promotion Gate (409 on Fail)"]
        Analytics["Dashboard & Filterable Analytics API"]
    end

    subgraph Agents["QAOrchestratorAgent + Specialist Subagents"]
        A1["1. IntakeGuardAgent\n(Injection Scanner + Nonce Isolation)"]
        A2["2. ClaimExtractorAgent\n(Agent Claims & Queries)"]
        A3["3. KBRetrieverAgent\n(Tenant-Scoped Hybrid RAG RRF)"]
        A4["4. ComplianceJudgeAgent\n(Structured JSON Judge + Repair/Fallback)"]
        Det["5. DeterministicScorer\n(Evidence Floor + Weights + Compliance Gate)"]
        A1 --> A2 --> A3 --> A4 --> Det
    end

    subgraph Worker["DB-Backed Async Worker (python -m app.worker)"]
        Q["SKIP LOCKED (Postgres) / Optimistic Lease (SQLite)\nIdempotency + Backoff Retries + Cancel + Stall Recovery"]
    end

    subgraph Providers["Swappable LLMProvider"]
        G["Google Gemini (2.5-flash / 2.5-flash-lite)"]
        B["AWS Bedrock Converse (Nova Lite / Micro / Pro)"]
        M["MockGeminiProvider (Deterministic Tests)"]
    end

    subgraph DB["Dual-Mode Data & Vector Store"]
        PG["PostgreSQL 16 + pgvector (VECTOR 768) + tsvector"]
        SQL["SQLite (aiosqlite) + Python Cosine & BM25 Fallback"]
    end

    Client -->|HTTPS + Bearer JWT| Auth
    Auth --> Ingest & Review & Reg & Analytics
    Ingest --> DB
    Review -->|Enqueue w/ Idempotency Key| DB
    Q -->|Claim & Execute| Agents
    A3 -->|org_id Pre-Filtered RRF| DB
    A2 & A4 --> Providers
    Agents -->|Save Immutable Eval + Trace| DB
```
