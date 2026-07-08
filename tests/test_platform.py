"""Cross-module smoke tests: health, dashboard rollup, full workflow."""


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"


def test_dashboard_summary_reflects_state(client):
    empty = client.get("/api/dashboard/summary").json()
    assert empty["devices"]["total"] == 0

    client.post("/api/discovery/run", json={
        "target": "10.40.0.0/24", "method": "simulated", "site": "sum"})
    client.post("/api/monitoring/poll")

    summary = client.get("/api/dashboard/summary").json()
    assert summary["devices"]["total"] == 12
    assert summary["devices"]["up"] == 12
    assert summary["ipam"]["networks"] == 1
    assert summary["ipam"]["addresses"] == 12
    assert summary["topology"]["nodes"] == 12
    assert summary["topology"]["links"] >= 11


def test_full_ddi_workflow(client):
    """Discover -> IPAM allocate -> DNS register with PTR -> DHCP scope."""
    client.post("/api/discovery/run", json={
        "target": "10.60.0.0/24", "method": "simulated", "site": "flow"})
    net = next(n for n in client.get("/api/ipam/networks").json()
               if n["cidr"] == "10.60.0.0/24")

    ip = client.post(f"/api/ipam/networks/{net['id']}/next-ip",
                     json={"hostname": "app01"}).json()

    zone = client.post("/api/dns/zones", json={"name": "flow.netx"}).json()
    client.post(f"/api/dns/zones/{zone['id']}/records", json={
        "name": "app01", "rtype": "A", "value": ip["address"], "create_ptr": True})

    scope = client.post("/api/dhcp/scopes", json={
        "name": "flow-pool", "subnet": "10.60.0.0/24", "network_id": net["id"],
        "range_start": "10.60.0.150", "range_end": "10.60.0.170",
        "router": "10.60.0.1", "domain_name": "flow.netx"}).json()
    lease = client.post(f"/api/dhcp/scopes/{scope['id']}/leases",
                        json={"mac": "02:42:ac:11:00:02", "hostname": "dhcp-client"}).json()

    summary = client.get("/api/dashboard/summary").json()
    assert summary["dns"]["zones"] == 2  # forward + auto-created reverse
    assert summary["dhcp"]["active_leases"] == 1

    ips = client.get(f"/api/ipam/networks/{net['id']}/ips").json()
    addresses = {i["address"] for i in ips}
    assert ip["address"] in addresses
    assert lease["ip"] in addresses  # DHCP lease auto-registered in IPAM
