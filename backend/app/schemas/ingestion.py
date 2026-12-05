"""Knowledge base and conversation Pydantic v2 schemas."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import ConversationChannel, KnowledgeCategory, SourceFormat


class KnowledgeDocCreate(BaseModel):
    doc_code: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=2, max_length=255)
    category: KnowledgeCategory = KnowledgeCategory.POLICY
    version: str = Field(default="1.0", max_length=32)
    content: str = Field(min_length=20)


class KnowledgeChunkOut(BaseModel):
    id: str
    document_id: str
    chunk_index: int
    section_heading: str
    chunk_text: str
    token_count: int

    model_config = {"from_attributes": True}


class KnowledgeDocOut(BaseModel):
    id: str
    organization_id: str
    doc_code: str
    title: str
    category: KnowledgeCategory
    version: str
    source_filename: str
    is_active: bool
    created_at: datetime
    chunk_count: int = 0

    model_config = {"from_attributes": True}


class KnowledgeDocDetailOut(KnowledgeDocOut):
    content: str
    chunks: list[KnowledgeChunkOut] = []


class HybridSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)
    category: KnowledgeCategory | None = None


class HybridSearchHit(BaseModel):
    chunk_id: str
    document_id: str
    doc_code: str
    doc_title: str
    category: str
    section_heading: str
    chunk_text: str
    vector_score: float
    lexical_score: float
    rrf_score: float
    confidence: float


class HybridSearchResponse(BaseModel):
    query: str
    organization_id: str
    mode: str
    hits: list[HybridSearchHit]


class ConversationTurnIn(BaseModel):
    speaker_role: str = Field(pattern=r"^(customer|agent|system)$")
    speaker_name: str = Field(default="Speaker", max_length=160)
    timestamp: datetime | None = None
    text: str = Field(min_length=1)


class ConversationCreate(BaseModel):
    external_id: str = Field(min_length=2, max_length=100)
    channel: ConversationChannel = ConversationChannel.CHAT
    subject: str = Field(default="", max_length=255)
    customer_name: str = Field(default="Customer", max_length=160)
    assigned_agent_id: str | None = None
    assigned_agent_email: str | None = None
    assigned_agent_name: str = Field(default="Support Agent", max_length=160)
    metadata_json: dict = Field(default_factory=dict)
    turns: list[ConversationTurnIn] = Field(min_length=1)


class ConversationTextImport(BaseModel):
    format: SourceFormat
    channel: ConversationChannel = ConversationChannel.CHAT
    content: str = Field(min_length=5)


class ConversationTurnOut(BaseModel):
    id: str
    turn_index: int
    speaker_role: str
    speaker_name: str
    timestamp: datetime
    text: str

    model_config = {"from_attributes": True}


class ConversationOut(BaseModel):
    id: str
    organization_id: str
    external_id: str
    channel: ConversationChannel
    source_format: SourceFormat
    subject: str
    customer_name: str
    assigned_agent_id: str | None
    assigned_agent_name: str
    started_at: datetime
    ended_at: datetime | None
    status: str
    created_at: datetime
    turn_count: int = 0

    model_config = {"from_attributes": True}


class ConversationDetailOut(ConversationOut):
    metadata_json: dict
    turns: list[ConversationTurnOut] = []
