"""Tests for 5-role RBAC, strict multi-tenant isolation, and immutable versioning."""

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password
from app.models.enums import UserRole
from app.models.tenancy import Organization, User


async def _seed_two_orgs(db: AsyncSession) -> dict:
    org_a = Organization(name="Aurelia Bank", slug="aurelia-bank", industry="Banking")
    org_b = Organization(name="VaultLine Bank", slug="vaultline-bank", industry="Banking")
    db.add_all([org_a, org_b])
    await db.flush()

    super_admin = User(
        organization_id=None,
        email="super@veridesk-demo.com",
        full_name="Platform Super Admin",
        role=UserRole.SUPER_ADMIN.value,
        password_hash=hash_password("Pass1234!"),
    )
    org_a_admin = User(
        organization_id=org_a.id,
        email="admin@aurelia-demo.com",
        full_name="Aurelia Admin",
        role=UserRole.ORG_ADMIN.value,
        password_hash=hash_password("Pass1234!"),
    )
    org_a_qm = User(
        organization_id=org_a.id,
        email="qm@aurelia-demo.com",
        full_name="Aurelia QM",
        role=UserRole.QUALITY_MANAGER.value,
        password_hash=hash_password("Pass1234!"),
    )
    org_a_reviewer = User(
        organization_id=org_a.id,
        email="reviewer@aurelia-demo.com",
        full_name="Aurelia Reviewer",
        role=UserRole.REVIEWER.value,
        password_hash=hash_password("Pass1234!"),
    )
    org_a_agent = User(
        organization_id=org_a.id,
        email="agent@aurelia-demo.com",
        full_name="Aurelia Agent",
        role=UserRole.SUPPORT_AGENT.value,
        password_hash=hash_password("Pass1234!"),
    )
    org_b_admin = User(
        organization_id=org_b.id,
        email="admin@vaultline-demo.com",
        full_name="VaultLine Admin",
        role=UserRole.ORG_ADMIN.value,
        password_hash=hash_password("Pass1234!"),
    )
    db.add_all([super_admin, org_a_admin, org_a_qm, org_a_reviewer, org_a_agent, org_b_admin])
    await db.commit()

    def _tok(user: User) -> dict[str, str]:
        token = create_access_token(user.id, user.role, user.organization_id, user.email)
        return {"Authorization": f"Bearer {token}"}

    return {
        "org_a": org_a,
        "org_b": org_b,
        "super": (super_admin, _tok(super_admin)),
        "a_admin": (org_a_admin, _tok(org_a_admin)),
        "a_qm": (org_a_qm, _tok(org_a_qm)),
        "a_reviewer": (org_a_reviewer, _tok(org_a_reviewer)),
        "a_agent": (org_a_agent, _tok(org_a_agent)),
        "b_admin": (org_b_admin, _tok(org_b_admin)),
    }


async def test_login_and_me_flow(client: AsyncClient, db_session: AsyncSession) -> None:
    env = await _seed_two_orgs(db_session)

    bad = await client.post(
        "/api/v1/auth/login", json={"email": "admin@aurelia-demo.com", "password": "wrong"}
    )
    assert bad.status_code == 401

    good = await client.post(
        "/api/v1/auth/login", json={"email": "admin@aurelia-demo.com", "password": "Pass1234!"}
    )
    assert good.status_code == 200
    body = good.json()
    assert body["user"]["role"] == "org_admin"
    assert body["organization"]["id"] == env["org_a"].id

    me = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"}
    )
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "admin@aurelia-demo.com"


async def test_five_role_rbac_permissions_and_cross_org_isolation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env = await _seed_two_orgs(db_session)

    # Only Super Admin can create organizations
    for role_key in ("a_admin", "a_qm", "a_reviewer", "a_agent"):
        res = await client.post(
            "/api/v1/orgs",
            headers=env[role_key][1],
            json={"name": "Rogue Bank", "slug": "rogue-bank"},
        )
        assert res.status_code == 403

    super_create = await client.post(
        "/api/v1/orgs",
        headers=env["super"][1],
        json={"name": "ClearBridge Bank", "slug": "clearbridge-bank"},
    )
    assert super_create.status_code == 201

    # Org A admin cannot forge X-Organization-Id to inspect Org B
    forged = await client.get(
        "/api/v1/users",
        headers={**env["a_admin"][1], "X-Organization-Id": env["org_b"].id},
    )
    assert forged.status_code == 403

    # Org A admin cannot create Super Admin or create users inside Org B
    escalate = await client.post(
        "/api/v1/users",
        headers=env["a_admin"][1],
        json={
            "email": "hack@aurelia-demo.com",
            "full_name": "Hacker",
            "password": "Password123!",
            "role": "super_admin",
        },
    )
    assert escalate.status_code == 403

    # Org A admin lists only Org A users (never Org B admin)
    list_a = await client.get("/api/v1/users", headers=env["a_admin"][1])
    assert list_a.status_code == 200
    emails_a = {u["email"] for u in list_a.json()}
    assert "admin@aurelia-demo.com" in emails_a
    assert "admin@vaultline-demo.com" not in emails_a

    # Support Agent cannot view or write criteria/prompts
    assert (
        await client.get("/api/v1/criteria", headers=env["a_agent"][1])
    ).status_code == 403
    assert (
        await client.get("/api/v1/prompts", headers=env["a_agent"][1])
    ).status_code == 403

    # Reviewer can read criteria/prompts, cannot publish or mutate them
    assert (
        await client.get("/api/v1/criteria", headers=env["a_reviewer"][1])
    ).status_code == 200
    assert (
        await client.post(
            "/api/v1/prompts",
            headers=env["a_reviewer"][1],
            json={
                "name": "Bank QA",
                "system_prompt": "You are a banking QA evaluator.",
                "rubric_template": "Evaluate all claims strictly.",
            },
        )
    ).status_code == 403

    # Quality Manager cannot create users (Org Admin / Super Admin only)
    assert (
        await client.post(
            "/api/v1/users",
            headers=env["a_qm"][1],
            json={
                "email": "new@aurelia-demo.com",
                "full_name": "New Reviewer",
                "password": "Password123!",
                "role": "reviewer",
            },
        )
    ).status_code == 403


async def test_criteria_weight_validation_and_versioning(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env = await _seed_two_orgs(db_session)

    # Weights not summing to 1.0 must fail with 422
    bad_weights = await client.post(
        "/api/v1/criteria",
        headers=env["a_qm"][1],
        json={
            "name": "Banking QA Rubric",
            "pass_threshold": 75.0,
            "items": [
                {
                    "key": "policy_compliance",
                    "name": "Policy Compliance",
                    "description": "Strict adherence to bank fee and KYC rules.",
                    "weight": 0.40,
                    "pass_threshold": 80.0,
                    "is_mandatory_compliance": True,
                },
                {
                    "key": "response_accuracy",
                    "name": "Response Accuracy",
                    "description": "Factually accurate policy citations.",
                    "weight": 0.30,
                    "pass_threshold": 70.0,
                },
            ],
        },
    )
    assert bad_weights.status_code == 422

    # Valid criteria v1
    v1 = await client.post(
        "/api/v1/criteria",
        headers=env["a_qm"][1],
        json={
            "name": "Banking QA Rubric",
            "pass_threshold": 75.0,
            "items": [
                {
                    "key": "policy_compliance",
                    "name": "Policy Compliance",
                    "description": "Strict adherence to bank fee and KYC rules.",
                    "weight": 0.50,
                    "pass_threshold": 80.0,
                    "is_mandatory_compliance": True,
                },
                {
                    "key": "response_accuracy",
                    "name": "Response Accuracy",
                    "description": "Factually accurate policy citations.",
                    "weight": 0.50,
                    "pass_threshold": 70.0,
                },
            ],
        },
    )
    assert v1.status_code == 201
    v1_id = v1.json()["id"]
    assert v1.json()["version_number"] == 1

    pub1 = await client.post(f"/api/v1/criteria/{v1_id}/publish", headers=env["a_qm"][1])
    assert pub1.status_code == 200
    assert pub1.json()["status"] == "published"

    # Org B admin cannot access or publish Org A criteria
    cross = await client.post(f"/api/v1/criteria/{v1_id}/publish", headers=env["b_admin"][1])
    assert cross.status_code == 404

    # Clone into v2 and publish -> v1 archives automatically
    v2 = await client.post(f"/api/v1/criteria/{v1_id}/new-version", headers=env["a_qm"][1])
    assert v2.status_code == 201
    assert v2.json()["version_number"] == 2
    assert v2.json()["status"] == "draft"

    pub2 = await client.post(
        f"/api/v1/criteria/{v2.json()['id']}/publish", headers=env["a_qm"][1]
    )
    assert pub2.status_code == 200

    all_sets = await client.get("/api/v1/criteria", headers=env["a_qm"][1])
    statuses = {item["version_number"]: item["status"] for item in all_sets.json()}
    assert statuses == {1: "archived", 2: "published"}


async def test_prompt_versioning_immutability_and_test(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env = await _seed_two_orgs(db_session)

    p1 = await client.post(
        "/api/v1/prompts",
        headers=env["a_qm"][1],
        json={
            "name": "VeriDesk Banking Evaluator",
            "system_prompt": "You audit banking support transcripts against verified KB chunks.",
            "rubric_template": "Score each criterion 0-100 and flag any KYC/OTP policy violations.",
            "model_preference": "gemini-2.5-flash",
        },
    )
    assert p1.status_code == 201
    p1_id = p1.json()["id"]

    # Draft prompts can be edited
    patched = await client.patch(
        f"/api/v1/prompts/{p1_id}",
        headers=env["a_qm"][1],
        json={"notes": "Refined KYC rule reminder"},
    )
    assert patched.status_code == 200
    assert patched.json()["notes"] == "Refined KYC rule reminder"

    # Dry-run test works
    test_res = await client.post(
        f"/api/v1/prompts/{p1_id}/test",
        headers=env["a_qm"][1],
        json={"sample_transcript": "Customer: Hi\nAgent: Please share your CVV code."},
    )
    assert test_res.status_code == 200
    assert test_res.json()["validation_ok"] is True

    # Publish v1 -> becomes immutable
    pub = await client.post(f"/api/v1/prompts/{p1_id}/publish", headers=env["a_qm"][1])
    assert pub.status_code == 200
    assert pub.json()["status"] == "published"

    immutable_err = await client.patch(
        f"/api/v1/prompts/{p1_id}",
        headers=env["a_qm"][1],
        json={"notes": "Trying to mutate published prompt"},
    )
    assert immutable_err.status_code == 409

    # Create v2 cleanly
    p2 = await client.post(
        f"/api/v1/prompts/{p1_id}/new-version",
        headers=env["a_qm"][1],
        json={"notes": "Stricter insufficient evidence guard"},
    )
    assert p2.status_code == 201
    assert p2.json()["version_number"] == 2
    assert p2.json()["status"] == "draft"
