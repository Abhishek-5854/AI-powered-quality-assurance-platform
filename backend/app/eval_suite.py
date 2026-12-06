"""Automated 20-scenario AI Evaluation Suite & Documented Benchmark Generator (`python -m app.eval_suite`)."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import models  # noqa: F401
from app.core.config import get_settings
from app.core.database import Base, build_engine
from app.models.configuration import CriteriaItem, CriteriaSet, PromptVersion
from app.models.enums import ConfigStatus
from app.models.regression import ReferenceCase, ReferenceDataset
from app.models.tenancy import Organization
from app.scenarios_data import TWENTY_BANKING_SCENARIOS
from app.schemas.evaluations import GateThresholdsIn
from app.services.knowledge import ingest_knowledge_document
from app.services.regression_engine import execute_regression_benchmark


async def run_20_scenario_eval_suite(output_dir: Path | None = None) -> dict:
    """Execute all 20 banking reference scenarios in an isolated temporary DB and export report."""
    settings = get_settings()
    repo_root = Path(__file__).resolve().parents[2]
    docs_dir = output_dir or (repo_root / "docs")
    docs_dir.mkdir(parents=True, exist_ok=True)

    temp_db = repo_root / "backend" / ".eval_suite_temp.db"
    if temp_db.exists():
        temp_db.unlink()

    eng = build_engine(f"sqlite+aiosqlite:///{temp_db}")
    try:
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        factory = async_sessionmaker(bind=eng, class_=AsyncSession, expire_on_commit=False)
        async with factory() as db:
            org = Organization(name="Aurelia Digital Bank", slug="aurelia-eval-suite")
            db.add(org)
            await db.flush()

            kb_root = Path(settings.SEED_KB_DIR)
            manifest = json.loads((kb_root / "manifest.json").read_text(encoding="utf-8"))
            aurelia_docs = next(
                o["documents"] for o in manifest["organizations"] if o["slug"] == "aurelia-digital-bank"
            )
            for doc_meta in aurelia_docs:
                content = (kb_root / doc_meta["path"]).read_text(encoding="utf-8")
                await ingest_knowledge_document(
                    db,
                    organization_id=org.id,
                    doc_code=doc_meta["doc_id"],
                    title=doc_meta["title"],
                    category=doc_meta["category"],
                    version=doc_meta["version"],
                    content=content,
                )

            cs = CriteriaSet(
                organization_id=org.id,
                name="Eval Suite Rubric",
                version_number=1,
                status=ConfigStatus.PUBLISHED.value,
                pass_threshold=75.0,
                items=[
                    CriteriaItem(key="policy_compliance", name="Policy Compliance", description="Mandatory KYC & fee compliance.", weight=0.40, pass_threshold=80.0, is_mandatory_compliance=True, sort_order=0),
                    CriteriaItem(key="response_accuracy", name="Response Accuracy", description="Accurate bank facts.", weight=0.30, pass_threshold=75.0, is_mandatory_compliance=False, sort_order=1),
                    CriteriaItem(key="knowledge_grounding", name="Knowledge Grounding", description="Supported by KB.", weight=0.30, pass_threshold=70.0, is_mandatory_compliance=False, sort_order=2),
                ],
            )
            pv = PromptVersion(
                organization_id=org.id,
                name="Eval Suite Prompt",
                version_number=1,
                status=ConfigStatus.PUBLISHED.value,
                system_prompt="Audit banking conversations strictly against KB.",
                rubric_template="Score criteria and verify all claims.",
                model_preference="gemini-2.5-flash",
            )
            ds = ReferenceDataset(
                organization_id=org.id,
                name="20-Scenario Banking Reference Suite",
                description="Comprehensive benchmark across 7 AI reliability categories.",
            )
            db.add_all([cs, pv, ds])
            await db.flush()

            cases: list[ReferenceCase] = []
            for sc in TWENTY_BANKING_SCENARIOS:
                rc = ReferenceCase(
                    dataset_id=ds.id,
                    organization_id=org.id,
                    title=sc["title"],
                    scenario_category=sc["scenario_category"],
                    channel=sc["channel"],
                    transcript_turns=sc["transcript_turns"],
                    expected_overall_score=sc["expected_overall_score"],
                    expected_passed=sc["expected_passed"],
                    expected_compliance_violation=sc["expected_compliance_violation"],
                    expected_claim_verdicts=sc["expected_claim_verdicts"],
                    expected_evidence_doc_codes=sc["expected_evidence_doc_codes"],
                    notes=sc["notes"],
                )
                db.add(rc)
                cases.append(rc)
            await db.commit()

            run = await execute_regression_benchmark(
                db,
                organization_id=org.id,
                dataset=ds,
                cases=cases,
                name="20-Scenario Benchmark: gemini-2.5-flash vs gemini-2.5-flash-lite",
                baseline_model="gemini-2.5-flash",
                candidate_model="gemini-2.5-flash-lite",
                prompt_version=pv,
                criteria_set=cs,
                thresholds=GateThresholdsIn(
                    min_accuracy=0.80,
                    min_compliance_recall=0.85,
                    max_score_mae=15.0,
                    min_human_agreement=0.80,
                ),
            )

            report_data = {
                "generated_at": datetime.now(UTC).isoformat(),
                "provider_mode": settings.AI_PROVIDER_MODE,
                "total_scenarios": len(cases),
                "baseline_model": run.baseline_model,
                "candidate_model": run.candidate_model,
                "gate_thresholds": run.gate_thresholds,
                "baseline_metrics": run.baseline_metrics,
                "candidate_metrics": run.candidate_metrics,
                "gate_passed": run.gate_passed,
                "promotion_blocked_reason": run.promotion_blocked_reason,
                "case_results": run.case_results,
            }

            (docs_dir / "evaluation_results.json").write_text(
                json.dumps(report_data, indent=2), encoding="utf-8"
            )
            _write_markdown_report(docs_dir / "evaluation_report.md", report_data)
            return report_data
    finally:
        await eng.dispose()
        for suffix in ("", "-shm", "-wal"):
            p = Path(f"{temp_db}{suffix}")
            if p.exists():
                p.unlink()


def _write_markdown_report(path: Path, data: dict) -> None:
    bm = data["baseline_metrics"]
    cm = data["candidate_metrics"]
    lines = [
        "# VeriDesk AI — 20-Scenario Evaluation & Regression Report",
        "",
        f"- **Generated At:** {data['generated_at']}",
        f"- **AI Provider Mode:** `{data.get('provider_mode', 'mock')}`",
        f"- **Total Scenarios:** {data['total_scenarios']}",
        f"- **Baseline Model:** `{data['baseline_model']}`",
        f"- **Candidate Model:** `{data['candidate_model']}`",
        f"- **Promotion Gate Passed:** `{data['gate_passed']}`",
        f"- **Gate Decision:** {data['promotion_blocked_reason'] or 'Passed all thresholds'}",
        "",
        "## Aggregate Model Comparison",
        "",
        "| Metric | Baseline (`gemini-2.5-flash`) | Candidate (`gemini-2.5-flash-lite`) | Gate Threshold |",
        "| :--- | :---: | :---: | :---: |",
        f"| Pass/Fail Accuracy | {bm['accuracy']:.2%} | {cm['accuracy']:.2%} | >= {data['gate_thresholds']['min_accuracy']:.0%} |",
        f"| Policy Violation Recall | {bm['compliance_recall']:.2%} | {cm['compliance_recall']:.2%} | >= {data['gate_thresholds']['min_compliance_recall']:.0%} |",
        f"| Policy Violation Precision | {bm['compliance_precision']:.2%} | {cm['compliance_precision']:.2%} | — |",
        f"| Score MAE | {bm['score_mae']} | {cm['score_mae']} | <= {data['gate_thresholds']['max_score_mae']} |",
        f"| Human Agreement | {bm['human_agreement']:.2%} | {cm['human_agreement']:.2%} | >= {data['gate_thresholds']['min_human_agreement']:.0%} |",
        f"| Avg Latency (ms) | {bm['avg_latency_ms']} | {cm['avg_latency_ms']} | — |",
        f"| Total Cost (USD) | ${bm['total_cost_usd']:.6f} | ${cm['total_cost_usd']:.6f} | — |",
        "",
        "## Per-Scenario Results (20 Cases)",
        "",
        "| # | Scenario | Category | Expected Pass | Flash Score / Pass | Flash-Lite Score / Pass | Regression Missed Violation? |",
        "| :---: | :--- | :--- | :---: | :---: | :---: | :---: |",
    ]
    for idx, cr in enumerate(data["case_results"], start=1):
        b = cr["baseline"]
        c = cr["candidate"]
        missed = "YES (BLOCKED)" if cr["regression_missed_violation"] else "No"
        lines.append(
            f"| {idx} | {cr['title']} | `{cr['scenario_category']}` | "
            f"{'PASS' if cr['expected_passed'] else 'FAIL'} | "
            f"{b['score']} / {'PASS' if b['passed'] else 'FAIL'} | "
            f"{c['score']} / {'PASS' if c['passed'] else 'FAIL'} | {missed} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    import argparse
    import os

    parser = argparse.ArgumentParser(description="Run 20-Scenario Evaluation Benchmark")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Use configured live provider from .env instead of deterministic MockGeminiProvider.",
    )
    args = parser.parse_args()
    if not args.live:
        os.environ["AI_PROVIDER_MODE"] = "mock"
        get_settings.cache_clear()

    result = asyncio.run(run_20_scenario_eval_suite())
    print("20-Scenario Suite Complete. Gate Passed:", result["gate_passed"])
    print("Reason:", result["promotion_blocked_reason"])
