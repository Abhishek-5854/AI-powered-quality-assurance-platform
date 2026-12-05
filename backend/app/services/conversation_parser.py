"""Parsers and ingestion service for JSON, CSV, and TXT conversations (phone, email, chat)."""

import csv
import io
import json
import re
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation, ConversationTurn
from app.models.enums import ConversationChannel, SourceFormat
from app.models.tenancy import User
from app.schemas.ingestion import ConversationCreate, ConversationTurnIn

TXT_TURN_RE = re.compile(
    r"^(?:\[(?P<ts>[^\]]+)\]\s*)?(?P<role>customer|agent|system|user|support|from|to)"
    r"(?:\s*\((?P<name>[^)]+)\))?\s*:\s*(?P<text>.+)$",
    re.IGNORECASE,
)


def _parse_timestamp(raw: str | datetime | None) -> datetime:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=UTC)
    if not raw:
        return datetime.now(UTC)
    cleaned = str(raw).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(cleaned)
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        return datetime.now(UTC)


def _normalize_role(raw_role: str) -> str:
    low = raw_role.strip().lower()
    if low in {"customer", "user", "client", "caller", "from"}:
        return "customer"
    if low in {"agent", "support", "rep", "advisor", "to"}:
        return "agent"
    return "system"


def _normalize_channel(raw_channel: str | None, fallback: ConversationChannel) -> ConversationChannel:
    if not raw_channel:
        return fallback
    low = raw_channel.strip().lower()
    if low in {"phone", "call", "voice"}:
        return ConversationChannel.PHONE
    if low in {"email", "mail"}:
        return ConversationChannel.EMAIL
    if low in {"chat", "live_chat", "messaging"}:
        return ConversationChannel.CHAT
    return fallback


def parse_json_conversations(
    raw_text: str, default_channel: ConversationChannel = ConversationChannel.CHAT
) -> list[ConversationCreate]:
    """Parse single JSON conversation or array of conversations."""
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid JSON payload: {exc}",
        ) from exc

    items = data if isinstance(data, list) else [data]
    parsed: list[ConversationCreate] = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Conversation entry at index {idx} must be a JSON object.",
            )
        if "channel" not in item:
            item["channel"] = default_channel.value
        if "external_id" not in item:
            item["external_id"] = f"IMP-JSON-{uuid.uuid4().hex[:8].upper()}"
        parsed.append(ConversationCreate.model_validate(item))
    return parsed


def parse_csv_conversations(
    raw_text: str, default_channel: ConversationChannel = ConversationChannel.CHAT
) -> list[ConversationCreate]:
    """Parse multi-row CSV turns grouped by external_id / conversation_id."""
    reader = csv.DictReader(io.StringIO(raw_text.strip()))
    if not reader.fieldnames:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="CSV file is empty or missing header row.",
        )

    grouped: dict[str, dict] = {}
    for row_num, row in enumerate(reader, start=1):
        ext_id = (
            row.get("external_id")
            or row.get("conversation_id")
            or f"IMP-CSV-{uuid.uuid4().hex[:8].upper()}"
        ).strip()
        text_val = (row.get("text") or row.get("message") or "").strip()
        if not text_val:
            continue

        if ext_id not in grouped:
            grouped[ext_id] = {
                "external_id": ext_id,
                "channel": _normalize_channel(row.get("channel"), default_channel),
                "subject": (row.get("subject") or f"Imported {ext_id}").strip(),
                "customer_name": (row.get("customer_name") or "Customer").strip(),
                "assigned_agent_email": (row.get("assigned_agent_email") or row.get("agent_email") or "").strip() or None,
                "assigned_agent_name": (row.get("assigned_agent_name") or row.get("agent_name") or "Support Agent").strip(),
                "turns": [],
            }

        role = _normalize_role(row.get("speaker_role") or row.get("role") or "customer")
        speaker_name = (
            row.get("speaker_name")
            or (
                grouped[ext_id]["customer_name"]
                if role == "customer"
                else grouped[ext_id]["assigned_agent_name"]
            )
        ).strip()
        turn_idx = int(row["turn_index"]) if row.get("turn_index") else row_num
        grouped[ext_id]["turns"].append(
            (
                turn_idx,
                ConversationTurnIn(
                    speaker_role=role,
                    speaker_name=speaker_name,
                    timestamp=_parse_timestamp(row.get("timestamp")),
                    text=text_val,
                ),
            )
        )

    if not grouped:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No valid conversation turns found in CSV.",
        )

    results: list[ConversationCreate] = []
    for entry in grouped.values():
        sorted_turns = [t for _, t in sorted(entry["turns"], key=lambda x: x[0])]
        results.append(
            ConversationCreate(
                external_id=entry["external_id"],
                channel=entry["channel"],
                subject=entry["subject"],
                customer_name=entry["customer_name"],
                assigned_agent_email=entry["assigned_agent_email"],
                assigned_agent_name=entry["assigned_agent_name"],
                turns=sorted_turns,
            )
        )
    return results


def parse_txt_conversation(
    raw_text: str, default_channel: ConversationChannel = ConversationChannel.CHAT
) -> list[ConversationCreate]:
    """Parse structured TXT phone transcript, email thread, or chat log."""
    lines = [ln.rstrip() for ln in raw_text.replace("\r\n", "\n").split("\n") if ln.strip()]
    if not lines:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="TXT payload is empty.",
        )

    meta: dict[str, str] = {}
    turns: list[ConversationTurnIn] = []
    for line in lines:
        lower = line.lower()
        if lower.startswith("external-id:") or lower.startswith("conversation-id:"):
            meta["external_id"] = line.split(":", 1)[1].strip()
            continue
        if lower.startswith("channel:"):
            meta["channel"] = line.split(":", 1)[1].strip()
            continue
        if lower.startswith("subject:"):
            meta["subject"] = line.split(":", 1)[1].strip()
            continue
        if lower.startswith("customer-name:") or lower.startswith("customer name:"):
            meta["customer_name"] = line.split(":", 1)[1].strip()
            continue
        if lower.startswith("agent-name:") or lower.startswith("agent name:"):
            meta["assigned_agent_name"] = line.split(":", 1)[1].strip()
            continue
        if lower.startswith("agent-email:") or lower.startswith("agent email:"):
            meta["assigned_agent_email"] = line.split(":", 1)[1].strip()
            continue

        match = TXT_TURN_RE.match(line)
        if match:
            role = _normalize_role(match.group("role"))
            name = (
                match.group("name")
                or (
                    meta.get("customer_name", "Customer")
                    if role == "customer"
                    else meta.get("assigned_agent_name", "Support Agent")
                )
            ).strip()
            turns.append(
                ConversationTurnIn(
                    speaker_role=role,
                    speaker_name=name,
                    timestamp=_parse_timestamp(match.group("ts")),
                    text=match.group("text").strip(),
                )
            )
        elif turns:
            # Append continuation lines (common in multi-line emails) to previous turn
            turns[-1].text = f"{turns[-1].text}\n{line}"

    if not turns:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Could not parse speaker turns from TXT. Use 'Customer: ...' / 'Agent: ...' lines.",
        )

    channel = _normalize_channel(meta.get("channel"), default_channel)
    ext_id = meta.get("external_id") or f"IMP-TXT-{uuid.uuid4().hex[:8].upper()}"
    return [
        ConversationCreate(
            external_id=ext_id,
            channel=channel,
            subject=meta.get("subject", f"Imported {channel.value} transcript"),
            customer_name=meta.get("customer_name", "Customer"),
            assigned_agent_email=meta.get("assigned_agent_email"),
            assigned_agent_name=meta.get("assigned_agent_name", "Support Agent"),
            turns=turns,
        )
    ]


async def create_conversations_in_db(
    db: AsyncSession,
    *,
    organization_id: str,
    items: list[ConversationCreate],
    source_format: SourceFormat,
) -> list[Conversation]:
    """Persist parsed conversations and turns while matching org agents safely."""
    users_res = await db.execute(select(User).where(User.organization_id == organization_id))
    org_users = users_res.scalars().all()
    by_email = {u.email.lower(): u for u in org_users}
    by_name = {u.full_name.lower(): u for u in org_users}
    by_id = {u.id: u for u in org_users}

    created: list[Conversation] = []
    for item in items:
        matched_user: User | None = None
        if item.assigned_agent_id and item.assigned_agent_id in by_id:
            matched_user = by_id[item.assigned_agent_id]
        elif item.assigned_agent_email and item.assigned_agent_email.lower() in by_email:
            matched_user = by_email[item.assigned_agent_email.lower()]
        elif item.assigned_agent_name and item.assigned_agent_name.lower() in by_name:
            matched_user = by_name[item.assigned_agent_name.lower()]

        turn_timestamps = [_parse_timestamp(t.timestamp) for t in item.turns]
        started_at = min(turn_timestamps)
        ended_at = max(turn_timestamps)

        conv = Conversation(
            organization_id=organization_id,
            external_id=item.external_id,
            channel=item.channel.value,
            source_format=source_format.value,
            subject=item.subject,
            customer_name=item.customer_name,
            assigned_agent_id=matched_user.id if matched_user else None,
            assigned_agent_name=(
                matched_user.full_name if matched_user else item.assigned_agent_name
            ),
            started_at=started_at,
            ended_at=ended_at,
            metadata_json=item.metadata_json,
        )
        for idx, turn in enumerate(item.turns):
            conv.turns.append(
                ConversationTurn(
                    organization_id=organization_id,
                    turn_index=idx,
                    speaker_role=turn.speaker_role,
                    speaker_name=turn.speaker_name,
                    timestamp=_parse_timestamp(turn.timestamp),
                    text=turn.text,
                )
            )
        db.add(conv)
        created.append(conv)

    await db.commit()
    for conv in created:
        await db.refresh(conv)
    return created
