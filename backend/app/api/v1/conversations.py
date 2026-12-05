"""Conversation management and multi-format import (JSON, CSV, TXT) endpoints."""

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.deps import TenantContext, require_roles
from app.core.rbac import ALL_ROLES, CONVERSATION_WRITE_ROLES
from app.models.conversation import Conversation, ConversationTurn
from app.models.enums import ConversationChannel, SourceFormat, UserRole
from app.schemas.ingestion import (
    ConversationCreate,
    ConversationDetailOut,
    ConversationOut,
    ConversationTextImport,
    ConversationTurnOut,
)
from app.services.conversation_parser import (
    create_conversations_in_db,
    parse_csv_conversations,
    parse_json_conversations,
    parse_txt_conversation,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])


def _to_conv_out(conv: Conversation, turn_count: int) -> ConversationOut:
    return ConversationOut(
        id=conv.id,
        organization_id=conv.organization_id,
        external_id=conv.external_id,
        channel=ConversationChannel(conv.channel),
        source_format=SourceFormat(conv.source_format),
        subject=conv.subject,
        customer_name=conv.customer_name,
        assigned_agent_id=conv.assigned_agent_id,
        assigned_agent_name=conv.assigned_agent_name,
        started_at=conv.started_at,
        ended_at=conv.ended_at,
        status=conv.status,
        created_at=conv.created_at,
        turn_count=turn_count,
    )


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    channel: ConversationChannel | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    ctx: TenantContext = Depends(require_roles(*ALL_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[ConversationOut]:
    """List conversations inside active org. Support Agents only see conversations assigned to them."""
    org_id = ctx.require_org_id()
    stmt = (
        select(
            Conversation,
            func.count(ConversationTurn.id).label("turn_count"),
        )
        .outerjoin(ConversationTurn, ConversationTurn.conversation_id == Conversation.id)
        .where(Conversation.organization_id == org_id)
        .group_by(Conversation.id)
        .order_by(Conversation.started_at.desc())
    )
    if ctx.role == UserRole.SUPPORT_AGENT:
        stmt = stmt.where(Conversation.assigned_agent_id == ctx.user.id)
    if channel:
        stmt = stmt.where(Conversation.channel == channel.value)
    if status_filter:
        stmt = stmt.where(Conversation.status == status_filter)

    rows = (await db.execute(stmt)).all()
    return [_to_conv_out(conv, int(count or 0)) for conv, count in rows]


@router.get("/{conversation_id}", response_model=ConversationDetailOut)
async def get_conversation_detail(
    conversation_id: str,
    ctx: TenantContext = Depends(require_roles(*ALL_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> ConversationDetailOut:
    """Get a single conversation with turns; enforces Support Agent assignment scope."""
    org_id = ctx.require_org_id()
    stmt = (
        select(Conversation)
        .options(selectinload(Conversation.turns))
        .where(
            Conversation.id == conversation_id,
            Conversation.organization_id == org_id,
        )
    )
    if ctx.role == UserRole.SUPPORT_AGENT:
        stmt = stmt.where(Conversation.assigned_agent_id == ctx.user.id)

    conv = (await db.execute(stmt)).scalar_one_or_none()
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    turns = sorted(conv.turns, key=lambda t: t.turn_index)
    return ConversationDetailOut(
        **_to_conv_out(conv, len(turns)).model_dump(),
        metadata_json=conv.metadata_json or {},
        turns=[ConversationTurnOut.model_validate(t) for t in turns],
    )


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    payload: ConversationCreate,
    ctx: TenantContext = Depends(require_roles(*CONVERSATION_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> ConversationOut:
    """Create a single conversation via JSON payload."""
    org_id = ctx.require_org_id()
    created = await create_conversations_in_db(
        db,
        organization_id=org_id,
        items=[payload],
        source_format=SourceFormat.JSON,
    )
    return _to_conv_out(created[0], len(payload.turns))


@router.post("/import-text", response_model=list[ConversationOut], status_code=status.HTTP_201_CREATED)
async def import_conversations_from_text(
    payload: ConversationTextImport,
    ctx: TenantContext = Depends(require_roles(*CONVERSATION_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[ConversationOut]:
    """Import one or more conversations from raw JSON, CSV, or TXT text."""
    org_id = ctx.require_org_id()
    if payload.format == SourceFormat.JSON:
        items = parse_json_conversations(payload.content, payload.channel)
    elif payload.format == SourceFormat.CSV:
        items = parse_csv_conversations(payload.content, payload.channel)
    elif payload.format == SourceFormat.TXT:
        items = parse_txt_conversation(payload.content, payload.channel)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supported import formats are json, csv, and txt.",
        )

    created = await create_conversations_in_db(
        db,
        organization_id=org_id,
        items=items,
        source_format=payload.format,
    )
    return [_to_conv_out(conv, len(item.turns)) for conv, item in zip(created, items)]


@router.post("/import-file", response_model=list[ConversationOut], status_code=status.HTTP_201_CREATED)
async def import_conversations_from_file(
    file: UploadFile = File(...),
    channel: ConversationChannel = Form(ConversationChannel.CHAT),
    ctx: TenantContext = Depends(require_roles(*CONVERSATION_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[ConversationOut]:
    """Upload a .json, .csv, or .txt conversation file and normalize into tenant storage."""
    org_id = ctx.require_org_id()
    filename = (file.filename or "").lower()
    raw_bytes = await file.read()
    try:
        content = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Uploaded file must be UTF-8 encoded.",
        ) from exc

    if filename.endswith(".json"):
        fmt = SourceFormat.JSON
        items = parse_json_conversations(content, channel)
    elif filename.endswith(".csv"):
        fmt = SourceFormat.CSV
        items = parse_csv_conversations(content, channel)
    elif filename.endswith(".txt"):
        fmt = SourceFormat.TXT
        items = parse_txt_conversation(content, channel)
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unsupported file extension. Upload .json, .csv, or .txt.",
        )

    created = await create_conversations_in_db(
        db,
        organization_id=org_id,
        items=items,
        source_format=fmt,
    )
    return [_to_conv_out(conv, len(item.turns)) for conv, item in zip(created, items)]
