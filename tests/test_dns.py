def _zone(client, name="example.com"):
    return client.post("/api/dns/zones", json={"name": name}).json()


def test_zone_and_record_lifecycle(client):
    zone = _zone(client)
    assert zone["name"] == "example.com."
    assert zone["serial"] > 0

    resp = client.post(f"/api/dns/zones/{zone['id']}/records",
                       json={"name": "www", "rtype": "A", "value": "10.0.0.10"})
    assert resp.status_code == 201

    records = client.get(f"/api/dns/zones/{zone['id']}/records").json()
    assert len(records) == 1 and records[0]["rtype"] == "A"

    zones = client.get("/api/dns/zones").json()
    assert zones[0]["serial"] > zone["serial"]  # serial bumped on record add


def test_record_validation(client):
    zone = _zone(client, "corp.local")
    bad_a = client.post(f"/api/dns/zones/{zone['id']}/records",
                        json={"name": "x", "rtype": "A", "value": "not-an-ip"})
    assert bad_a.status_code == 422
    bad_type = client.post(f"/api/dns/zones/{zone['id']}/records",
                           json={"name": "x", "rtype": "BOGUS", "value": "y"})
    assert bad_type.status_code == 422
    client.post(f"/api/dns/zones/{zone['id']}/records",
                json={"name": "app", "rtype": "A", "value": "10.0.0.20"})
    cname_conflict = client.post(f"/api/dns/zones/{zone['id']}/records",
                                 json={"name": "app", "rtype": "CNAME", "value": "other.corp.local."})
    assert cname_conflict.status_code == 422


def test_auto_ptr_creates_reverse_zone(client):
    zone = _zone(client, "netx.io")
    resp = client.post(f"/api/dns/zones/{zone['id']}/records",
                       json={"name": "gw", "rtype": "A", "value": "192.168.1.1",
                             "create_ptr": True})
    assert resp.status_code == 201

    zones = client.get("/api/dns/zones").json()
    reverse = [z for z in zones if z["kind"] == "reverse"]
    assert len(reverse) == 1
    assert reverse[0]["name"] == "1.168.192.in-addr.arpa."

    records = client.get(f"/api/dns/zones/{reverse[0]['id']}/records").json()
    assert records[0]["rtype"] == "PTR"
    assert records[0]["name"] == "1"
    assert records[0]["value"] == "gw.netx.io."


def test_bind_export(client):
    zone = _zone(client, "export.test")
    client.post(f"/api/dns/zones/{zone['id']}/records",
                json={"name": "mail", "rtype": "A", "value": "10.9.9.9"})
    client.post(f"/api/dns/zones/{zone['id']}/records",
                json={"name": "@", "rtype": "MX", "value": "mail.export.test.",
                      "priority": 10})
    text = client.get(f"/api/dns/zones/{zone['id']}/export").text
    assert "$ORIGIN export.test." in text
    assert "IN\tSOA" in text
    assert "mail\t\tIN\tA\t10.9.9.9" in text
    assert "IN\tMX\t10 mail.export.test." in text


def test_duplicate_zone_rejected(client):
    _zone(client, "dup.zone")
    resp = client.post("/api/dns/zones", json={"name": "dup.zone"})
    assert resp.status_code == 409
