"""Tests for JSON/CSV/TXT conversation import, Support Agent scoping, and tenant-isolated Hybrid RAG."""

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password
from app.models.enums import UserRole
from app.models.tenancy import Organization, User


async def _setup_banking_orgs(db: AsyncSession) -> dict:
    org_a = Organization(name="Aurelia Digital Bank", slug="aurelia-digital-bank")
    org_v = Organization(name="VaultLine Commercial Bank", slug="vaultline-commercial-bank")
    db.add_all([org_a, org_v])
    await db.flush()

    a_qm = User(
        organization_id=org_a.id,
        email="qm@aurelia-demo.com",
        full_name="Aurelia QM",
        role=UserRole.QUALITY_MANAGER.value,
        password_hash=hash_password("Pass1234!"),
    )
    a_agent1 = User(
        organization_id=org_a.id,
        email="maya@aurelia-demo.com",
        full_name="Maya Patel",
        role=UserRole.SUPPORT_AGENT.value,
        password_hash=hash_password("Pass1234!"),
    )
    a_agent2 = User(
        organization_id=org_a.id,
        email="liam@aurelia-demo.com",
        full_name="Liam Chen",
        role=UserRole.SUPPORT_AGENT.value,
        password_hash=hash_password("Pass1234!"),
    )
    v_qm = User(
        organization_id=org_v.id,
        email="qm@vaultline-demo.com",
        full_name="VaultLine QM",
        role=UserRole.QUALITY_MANAGER.value,
        password_hash=hash_password("Pass1234!"),
    )
    db.add_all([a_qm, a_agent1, a_agent2, v_qm])
    await db.commit()

    def _hdr(u: User) -> dict[str, str]:
        return {"Authorization": f"Bearer {create_access_token(u.id, u.role, u.organization_id, u.email)}"}

    return {
        "org_a": org_a,
        "org_v": org_v,
        "a_qm": (a_qm, _hdr(a_qm)),
        "a_agent1": (a_agent1, _hdr(a_agent1)),
        "a_agent2": (a_agent2, _hdr(a_agent2)),
        "v_qm": (v_qm, _hdr(v_qm)),
    }


async def test_import_json_csv_txt_and_agent_isolation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env = await _setup_banking_orgs(db_session)

    # 1. JSON chat conversation assigned to Maya
    json_payload = """
    {
      "external_id": "CHAT-1001",
      "channel": "chat",
      "subject": "Overdraft fee reversal",
      "customer_name": "Elena Brooks",
      "assigned_agent_email": "maya@aurelia-demo.com",
      "turns": [
        {"speaker_role": "customer", "speaker_name": "Elena Brooks", "timestamp": "2026-02-01T10:00:00Z", "text": "Hi, I was charged a $35 overdraft fee."},
        {"speaker_role": "agent", "speaker_name": "Maya Patel", "timestamp": "2026-02-01T10:01:00Z", "text": "I can issue a one-time $35 courtesy waiver since you have none in 12 months."}
      ]
    }
    """
    r_json = await client.post(
        "/api/v1/conversations/import-text",
        headers=env["a_qm"][1],
        json={"format": "json", "channel": "chat", "content": json_payload},
    )
    assert r_json.status_code == 201
    conv_maya_id = r_json.json()[0]["id"]
    assert r_json.json()[0]["assigned_agent_id"] == env["a_agent1"][0].id

    # 2. CSV email conversation assigned to Liam
    csv_payload = (
        "external_id,channel,subject,customer_name,assigned_agent_email,turn_index,speaker_role,speaker_name,timestamp,text\n"
        "EMAIL-2001,email,Wire cutoff question,Noah Reed,liam@aurelia-demo.com,0,customer,Noah Reed,2026-02-02T09:00:00Z,What is the domestic wire cutoff?\n"
        "EMAIL-2001,email,Wire cutoff question,Noah Reed,liam@aurelia-demo.com,1,agent,Liam Chen,2026-02-02T09:15:00Z,Our domestic wire cutoff is 4:00 PM EST.\n"
    )
    r_csv = await client.post(
        "/api/v1/conversations/import-text",
        headers=env["a_qm"][1],
        json={"format": "csv", "channel": "email", "content": csv_payload},
    )
    assert r_csv.status_code == 201
    conv_liam_id = r_csv.json()[0]["id"]
    assert r_csv.json()[0]["channel"] == "email"
    assert r_csv.json()[0]["turn_count"] == 2

    # 3. TXT phone transcript upload via multipart file
    txt_payload = (
        "External-ID: PHONE-3001\n"
        "Channel: phone\n"
        "Subject: Lost debit card\n"
        "Customer-Name: Priya Nair\n"
        "Agent-Email: maya@aurelia-demo.com\n"
        "[2026-02-03T14:00:00Z] Customer (Priya Nair): I lost my debit card on the train.\n"
        "[2026-02-03T14:01:00Z] Agent (Maya Patel): Let us verify two factors and immediately cancel your card.\n"
    )
    r_txt = await client.post(
        "/api/v1/conversations/import-file",
        headers=env["a_qm"][1],
        files={"file": ("call_3001.txt", txt_payload.encode("utf-8"), "text/plain")},
        data={"channel": "phone"},
    )
    assert r_txt.status_code == 201
    assert r_txt.json()[0]["channel"] == "phone"
    assert r_txt.json()[0]["source_format"] == "txt"

    # Support Agent Maya sees only her 2 conversations, never Liam's email
    maya_list = await client.get("/api/v1/conversations", headers=env["a_agent1"][1])
    assert maya_list.status_code == 200
    maya_ids = {c["id"] for c in maya_list.json()}
    assert conv_maya_id in maya_ids
    assert conv_liam_id not in maya_ids

    # Maya gets 404 when trying to inspect Liam's conversation directly
    forbidden_detail = await client.get(
        f"/api/v1/conversations/{conv_liam_id}", headers=env["a_agent1"][1]
    )
    assert forbidden_detail.status_code == 404


async def test_kb_hybrid_search_and_cross_tenant_isolation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env = await _setup_banking_orgs(db_session)

    # Ingest Org A (Aurelia) $35 overdraft policy
    res_a = await client.post(
        "/api/v1/knowledge",
        headers=env["a_qm"][1],
        json={
            "doc_code": "AUR-REF-001",
            "title": "Overdraft and Fee Reversal Guidelines",
            "category": "refund_guideline",
            "version": "2.1",
            "content": (
                "## Courtesy Fee Waiver\n"
                "Tier-1 agents may approve one courtesy overdraft fee waiver up to $35.00 "
                "per rolling 12-month period for active accounts."
            ),
        },
    )
    assert res_a.status_code == 201
    assert res_a.json()["chunk_count"] >= 1

    # Ingest Org V (VaultLine) $250 commercial waiver policy
    res_v = await client.post(
        "/api/v1/knowledge",
        headers=env["v_qm"][1],
        json={
            "doc_code": "VLT-REF-001",
            "title": "Commercial Treasury Fee Waiver Guidelines",
            "category": "refund_guideline",
            "version": "2.2",
            "content": (
                "## Commercial Relationship Waiver\n"
                "Commercial support may approve treasury fee reversals up to $250.00 per quarter."
            ),
        },
    )
    assert res_v.status_code == 201

    # Aurelia search must retrieve AUR-REF-001 ($35) and NEVER VaultLine's VLT-REF-001 ($250)
    search_a = await client.post(
        "/api/v1/knowledge/search",
        headers=env["a_qm"][1],
        json={"query": "courtesy overdraft fee waiver limit $250 VLT-REF-001", "top_k": 5},
    )
    assert search_a.status_code == 200
    hits_a = search_a.json()["hits"]
    assert len(hits_a) >= 1
    doc_codes_a = {h["doc_code"] for h in hits_a}
    assert "AUR-REF-001" in doc_codes_a
    assert "VLT-REF-001" not in doc_codes_a
