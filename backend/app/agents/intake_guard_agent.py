"""Subagent 1: Prompt-injection detection and untrusted transcript sandboxing."""

import time

from app.agents.base import AgentResult
from app.services.security_guard import SanitizedTranscriptResult, scan_and_sandbox_transcript


class IntakeGuardAgent:
    """Scans conversation turns for prompt-injection attacks and isolates untrusted text."""

    name = "IntakeGuardAgent"
    stage = "1_sanitize_and_injection_guard"

    async def run(self, turns: list[dict]) -> AgentResult[SanitizedTranscriptResult]:
        t0 = time.perf_counter()
        sanitized = scan_and_sandbox_transcript(turns)
        duration_ms = int((time.perf_counter() - t0) * 1000)
        return AgentResult(
            agent_name=self.name,
            stage=self.stage,
            duration_ms=duration_ms,
            output=sanitized,
            details={
                "turn_count": len(turns),
                "injection_detected": sanitized.injection_detected,
                "signal_count": len(sanitized.signals),
                "nonce": sanitized.nonce,
            },
        )
