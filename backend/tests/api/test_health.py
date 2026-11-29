from httpx import AsyncClient


async def test_liveness(client: AsyncClient) -> None:
    res = await client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


async def test_readiness_reports_dependencies(client: AsyncClient) -> None:
    """Needs PostgreSQL and Redis running (docker compose / CI services)."""
    res = await client.get("/api/v1/health/ready")
    assert res.status_code == 200, res.json()
    assert res.json() == {"status": "ok", "database": True, "redis": True}


async def test_openapi_is_served(client: AsyncClient) -> None:
    res = await client.get("/api/v1/openapi.json")
    assert res.status_code == 200
    assert res.json()["info"]["title"] == "Cartopia API"
