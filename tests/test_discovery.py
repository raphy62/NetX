def test_simulated_discovery_populates_everything(client):
    resp = client.post("/api/discovery/run", json={
        "target": "10.10.0.0/24", "method": "simulated", "site": "hq"})
    assert resp.status_code == 200
    job = resp.json()
    assert job["status"] == "done"
    assert job["devices_found"] == 12  # 2 core + 2 dist + 1 fw + 4 access + 3 servers

    devices = client.get("/api/devices").json()
    assert len(devices) == 12
    roles = {d["role"] for d in devices}
    assert {"router", "switch", "firewall", "server"} <= roles
    assert all(d["status"] == "up" for d in devices)

    # IPAM was auto-populated with the swept prefix and every device address.
    nets = client.get("/api/ipam/networks").json()
    assert any(n["cidr"] == "10.10.0.0/24" for n in nets)
    net = next(n for n in nets if n["cidr"] == "10.10.0.0/24")
    assert net["used"] == 12

    # Topology was auto-built with links.
    graph = client.get("/api/topology/graph").json()
    assert len(graph["nodes"]) == 12
    assert len(graph["links"]) >= 11


def test_discovery_is_idempotent(client):
    for _ in range(2):
        client.post("/api/discovery/run", json={
            "target": "10.11.0.0/24", "method": "simulated", "site": "branch"})
    devices = client.get("/api/devices").json()
    assert len(devices) == 12  # upsert, not duplicate


def test_unknown_method_fails_cleanly(client):
    job = client.post("/api/discovery/run", json={
        "target": "10.12.0.0/24", "method": "warpdrive"}).json()
    assert job["status"] == "failed"
    assert "warpdrive" in job["detail"]


def test_jobs_listed(client):
    client.post("/api/discovery/run", json={
        "target": "10.13.0.0/24", "method": "simulated"})
    jobs = client.get("/api/discovery/jobs").json()
    assert jobs and jobs[0]["target"] == "10.13.0.0/24"
