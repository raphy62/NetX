SCOPE = {
    "name": "office",
    "subnet": "10.50.0.0/24",
    "range_start": "10.50.0.100",
    "range_end": "10.50.0.110",
    "router": "10.50.0.1",
    "dns_servers": "10.50.0.2, 10.50.0.3",
    "domain_name": "office.netx.local",
}


def _scope(client, **overrides):
    return client.post("/api/dhcp/scopes", json={**SCOPE, **overrides}).json()


def test_scope_validation(client):
    bad_range = client.post("/api/dhcp/scopes", json={
        **SCOPE, "name": "bad1", "range_end": "10.99.0.1"})
    assert bad_range.status_code == 422
    inverted = client.post("/api/dhcp/scopes", json={
        **SCOPE, "name": "bad2",
        "range_start": "10.50.0.110", "range_end": "10.50.0.100"})
    assert inverted.status_code == 422
    assert client.post("/api/dhcp/scopes", json=SCOPE).status_code == 201
    assert client.post("/api/dhcp/scopes", json=SCOPE).status_code == 409


def test_lease_allocation_renewal_and_release(client):
    scope = _scope(client)
    first = client.post(f"/api/dhcp/scopes/{scope['id']}/leases",
                        json={"mac": "AA:BB:CC:00:00:01", "hostname": "laptop1"}).json()
    assert first["ip"] == "10.50.0.100"
    assert first["mac"] == "aa:bb:cc:00:00:01"  # normalized

    # Same MAC renews the same address rather than consuming a new one.
    renewed = client.post(f"/api/dhcp/scopes/{scope['id']}/leases",
                          json={"mac": "aa:bb:cc:00:00:01"}).json()
    assert renewed["ip"] == "10.50.0.100"

    second = client.post(f"/api/dhcp/scopes/{scope['id']}/leases",
                         json={"mac": "aa:bb:cc:00:00:02"}).json()
    assert second["ip"] == "10.50.0.101"

    released = client.post(f"/api/dhcp/leases/{first['id']}/release").json()
    assert released["state"] == "released"
    third = client.post(f"/api/dhcp/scopes/{scope['id']}/leases",
                        json={"mac": "aa:bb:cc:00:00:03"}).json()
    assert third["ip"] == "10.50.0.100"  # freed address is reused


def test_reservation_wins(client):
    scope = _scope(client, name="resv-scope")
    client.post(f"/api/dhcp/scopes/{scope['id']}/reservations",
                json={"mac": "de:ad:be:ef:00:01", "ip": "10.50.0.105",
                      "hostname": "printer"})
    lease = client.post(f"/api/dhcp/scopes/{scope['id']}/leases",
                        json={"mac": "DE:AD:BE:EF:00:01"}).json()
    assert lease["ip"] == "10.50.0.105"
    assert lease["hostname"] == "printer"

    # Other clients never receive the reserved address.
    other = client.post(f"/api/dhcp/scopes/{scope['id']}/leases",
                        json={"mac": "aa:aa:aa:aa:aa:aa",
                              "requested_ip": "10.50.0.105"}).json()
    assert other["ip"] != "10.50.0.105"


def test_pool_exhaustion(client):
    scope = _scope(client, name="tiny", range_start="10.50.0.200",
                   range_end="10.50.0.201")
    assert client.post(f"/api/dhcp/scopes/{scope['id']}/leases",
                       json={"mac": "00:00:00:00:00:01"}).status_code == 201
    assert client.post(f"/api/dhcp/scopes/{scope['id']}/leases",
                       json={"mac": "00:00:00:00:00:02"}).status_code == 201
    assert client.post(f"/api/dhcp/scopes/{scope['id']}/leases",
                       json={"mac": "00:00:00:00:00:03"}).status_code == 409


def test_dhcp_ipam_integration(client):
    """Leases granted from a scope inside a managed network appear in IPAM."""
    net_id = client.post("/api/ipam/networks", json={"cidr": "10.50.0.0/24"}).json()["id"]
    scope = _scope(client, name="integrated")
    client.post(f"/api/dhcp/scopes/{scope['id']}/leases",
                json={"mac": "11:22:33:44:55:66", "hostname": "phone"})
    ips = client.get(f"/api/ipam/networks/{net_id}/ips").json()
    dhcp_ips = [ip for ip in ips if ip["source"] == "dhcp"]
    assert len(dhcp_ips) == 1
    assert dhcp_ips[0]["address"] == "10.50.0.100"
    assert dhcp_ips[0]["status"] == "dhcp"
    assert dhcp_ips[0]["hostname"] == "phone"


def test_exports(client):
    scope = _scope(client, name="exportable")
    client.post(f"/api/dhcp/scopes/{scope['id']}/reservations",
                json={"mac": "de:ad:be:ef:99:99", "ip": "10.50.0.108",
                      "hostname": "cam1"})
    isc = client.get("/api/dhcp/export?format=isc").text
    assert "subnet 10.50.0.0 netmask 255.255.255.0" in isc
    assert "range 10.50.0.100 10.50.0.110;" in isc
    assert "option routers 10.50.0.1;" in isc
    assert "hardware ethernet de:ad:be:ef:99:99;" in isc

    kea = client.get("/api/dhcp/export?format=kea").json()
    subnet = kea["Dhcp4"]["subnet4"][0]
    assert subnet["subnet"] == "10.50.0.0/24"
    assert subnet["pools"][0]["pool"] == "10.50.0.100 - 10.50.0.110"
    assert subnet["reservations"][0]["ip-address"] == "10.50.0.108"

    assert client.get("/api/dhcp/export?format=nope").status_code == 422
