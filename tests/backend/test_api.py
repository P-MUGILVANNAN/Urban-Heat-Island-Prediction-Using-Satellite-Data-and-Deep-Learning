import httpx
import pytest

from backend.app.core.database import Base, SessionLocal, engine
from backend.app.main import app
from scripts.seed_database import seed_database


@pytest.mark.asyncio
async def test_health_and_auth_rbac():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        # Login as researcher
        res = await client.post(
            "/api/v1/auth/login",
            json={"email": "researcher@uhi-research.org", "password": "Research@UHI2026!"},
        )
        assert res.status_code == 200
        user_token = res.json()["access_token"]
        assert res.json()["user"]["role"] == "user"

        # Ordinary user cannot access admin dashboard
        admin_attempt = await client.get(
            "/api/v1/admin/dashboard",
            headers={"Authorization": f"Bearer {user_token}"},
        )
        assert admin_attempt.status_code == 403

        # Login as admin
        admin_res = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@uhi-research.org", "password": "Admin@UHI2026!"},
        )
        assert admin_res.status_code == 200
        admin_token = admin_res.json()["access_token"]
        assert admin_res.json()["user"]["role"] == "admin"

        # Admin can access admin dashboard & study areas
        dash = await client.get(
            "/api/v1/admin/dashboard",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert dash.status_code == 200
        assert dash.json()["total_users"] >= 2

        areas = await client.get(
            "/api/v1/study-areas",
            headers={"Authorization": f"Bearer {user_token}"},
        )
        assert areas.status_code == 200
        assert any(a["city"] == "Chennai" for a in areas.json())
