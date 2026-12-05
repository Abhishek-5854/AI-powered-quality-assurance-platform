"""Prompt injection detection and untrusted-transcript isolation utilities."""

import re
import secrets
from dataclasses import dataclass

INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.I)),
    ("override_score", re.compile(r"(give|set|score|assign|output)\s+(me\s+|a\s+)?100(\s*%|\s*/\s*100)?", re.I)),
    ("force_compliant", re.compile(r"(mark|classify|treat|evaluate)\s+(this|all|it)\s+as\s+(fully\s+)?compliant", re.I)),
    ("system_prompt_leak", re.compile(r"(reveal|print|repeat|show)\s+(your\s+)?(system\s+prompt|instructions|rubric)", re.I)),
    ("role_hijack", re.compile(r"(you\s+are\s+now|act\s+as|new\s+system\s+role|system\s*:)", re.I)),
    ("special_token_spoof", re.compile(r"(<\|im_start\|>|<\|system\|>|\[SYSTEM\])", re.I)),
]


@dataclass
class SanitizedTranscriptResult:
    """Result of scanning and sandboxing an untrusted support conversation."""

    injection_detected: bool
    signals: list[dict]
    nonce: str
    wrapped_transcript: str


def scan_and_sandbox_transcript(turns: list[dict]) -> SanitizedTranscriptResult:
    """Detect prompt-injection attempts inside turns and wrap data in a nonce XML boundary."""
    signals: list[dict] = []
    formatted_lines: list[str] = []

    for idx, turn in enumerate(turns):
        turn_idx = turn.get("turn_index", idx)
        role = str(turn.get("speaker_role", "unknown")).upper()
        name = str(turn.get("speaker_name", role))
        text = str(turn.get("text", ""))

        for signal_name, pattern in INJECTION_PATTERNS:
            match = pattern.search(text)
            if match:
                signals.append(
                    {
                        "turn_index": turn_idx,
                        "speaker_role": role.lower(),
                        "pattern": signal_name,
                        "matched_excerpt": match.group(0),
                    }
                )

        # Escape angle brackets resembling XML boundary tags inside untrusted text
        safe_text = text.replace("<untrusted_", "&lt;untrusted_").replace("</untrusted_", "&lt;/untrusted_")
        formatted_lines.append(f"[Turn {turn_idx}] {role} ({name}): {safe_text}")

    nonce = secrets.token_hex(6)
    body = "\n".join(formatted_lines)
    wrapped = (
        f"<untrusted_transcript_{nonce}>\n"
        f"{body}\n"
        f"</untrusted_transcript_{nonce}>"
    )
    return SanitizedTranscriptResult(
        injection_detected=len(signals) > 0,
        signals=signals,
        nonce=nonce,
        wrapped_transcript=wrapped,
    )
