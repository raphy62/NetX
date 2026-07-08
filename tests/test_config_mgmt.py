def _device(client):
    return client.post("/api/devices", json={
        "hostname": "edge-r1", "mgmt_ip": "192.0.2.1",
        "vendor": "Cisco", "site": "lab"}).json()


def test_backup_versioning_dedup_and_diff(client):
    device = _device(client)
    v1 = client.post(f"/api/config/devices/{device['id']}/backup").json()
    assert v1["version"] == 1

    # Identical content must not create a new version.
    again = client.post(f"/api/config/devices/{device['id']}/backup").json()
    assert again["version"] == 1

    changed = client.post(
        f"/api/config/devices/{device['id']}/snapshots",
        json={"content": "hostname edge-r1\nsnmp-server community private RO\nend\n"},
    ).json()
    assert changed["version"] == 2

    diff = client.get(f"/api/config/diff?old_id={v1['id']}&new_id={changed['id']}").text
    assert diff.startswith("--- v1")
    assert "+snmp-server community private RO" in diff

    detail = client.get(f"/api/config/snapshots/{v1['id']}").json()
    assert "hostname edge-r1" in detail["content"]


def test_compliance_audit(client):
    device = _device(client)
    client.post(f"/api/config/devices/{device['id']}/backup")

    client.post("/api/config/policies", json={
        "name": "SSH required", "pattern": "transport input ssh",
        "must_match": True, "severity": "critical"})
    client.post("/api/config/policies", json={
        "name": "No telnet", "pattern": "transport input telnet",
        "must_match": False, "severity": "critical"})
    client.post("/api/config/policies", json={
        "name": "NTP configured", "pattern": r"^ntp server",
        "must_match": True, "severity": "warning"})

    results = client.get("/api/config/audit").json()
    by_name = {r["policy_name"]: r for r in results}
    assert by_name["SSH required"]["compliant"] is True
    assert by_name["No telnet"]["compliant"] is True
    assert by_name["NTP configured"]["compliant"] is False  # baseline lacks NTP


def test_audit_without_snapshot_is_empty(client):
    device = _device(client)
    client.post("/api/config/policies", json={
        "name": "anything", "pattern": "x", "must_match": True})
    assert client.get(f"/api/config/audit?device_id={device['id']}").json() == []
