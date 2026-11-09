def test_health_ok(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["service"] == "ledgerforge"
    assert body["checks"]["database"] == "ok"


def test_docs_page_available(client):
    assert client.get("/docs").status_code == 200
