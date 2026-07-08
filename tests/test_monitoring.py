def _seed_devices(client):
    client.post("/api/discovery/run", json={
        "target": "10.20.0.0/24", "method": "simulated", "site": "mon"})


def test_poll_writes_metrics_and_status(client):
    _seed_devices(client)
    result = client.post("/api/monitoring/poll").json()
    assert result["devices_polled"] == 12
    assert result["metrics_written"] > 0

    metrics = client.get("/api/monitoring/metrics?name=cpu_pct").json()
    assert metrics and all(m["name"] == "cpu_pct" for m in metrics)
    assert all(0 <= m["value"] <= 100 for m in metrics)


def test_default_rules_created(client):
    rules = client.get("/api/monitoring/rules").json()
    names = {r["name"] for r in rules}
    assert {"High CPU", "Device down"} <= names


def test_down_device_raises_and_clears_alert(client):
    _seed_devices(client)
    device = client.get("/api/devices").json()[0]
    client.patch(f"/api/devices/{device['id']}", json={"status": "down"})

    client.post("/api/monitoring/poll")
    alerts = client.get("/api/monitoring/alerts?status=active").json()
    down_alerts = [a for a in alerts if a["device_id"] == device["id"]
                   and "availability" in a["message"]]
    assert len(down_alerts) == 1

    # Recovery clears the alert on the next poll.
    client.patch(f"/api/devices/{device['id']}", json={"status": "up"})
    client.post("/api/monitoring/poll")
    still_active = [a for a in client.get("/api/monitoring/alerts?status=active").json()
                    if a["id"] == down_alerts[0]["id"]]
    assert not still_active


def test_ack_alert(client):
    _seed_devices(client)
    device = client.get("/api/devices").json()[0]
    client.patch(f"/api/devices/{device['id']}", json={"status": "down"})
    client.post("/api/monitoring/poll")
    alert = client.get("/api/monitoring/alerts?status=active").json()[0]
    acked = client.post(f"/api/monitoring/alerts/{alert['id']}/ack").json()
    assert acked["status"] == "acknowledged"


def test_custom_rule_crud(client):
    resp = client.post("/api/monitoring/rules", json={
        "name": "Interface saturation", "metric": "if_in_mbps",
        "operator": ">", "threshold": 900, "severity": "warning"})
    assert resp.status_code == 201
    rule_id = resp.json()["id"]
    assert client.delete(f"/api/monitoring/rules/{rule_id}").status_code == 204
