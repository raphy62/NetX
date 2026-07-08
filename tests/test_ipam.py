def test_network_crud_and_utilization(client):
    resp = client.post("/api/ipam/networks", json={"cidr": "10.0.0.0/24", "description": "lab"})
    assert resp.status_code == 201
    net_id = resp.json()["id"]

    nets = client.get("/api/ipam/networks").json()
    assert nets[0]["total"] == 254
    assert nets[0]["used"] == 0

    resp = client.post(f"/api/ipam/networks/{net_id}/ips",
                       json={"address": "10.0.0.5", "hostname": "srv1"})
    assert resp.status_code == 201
    assert client.get("/api/ipam/networks").json()[0]["used"] == 1


def test_invalid_and_overlapping_networks(client):
    assert client.post("/api/ipam/networks", json={"cidr": "10.0.0.5/24"}).status_code == 422
    assert client.post("/api/ipam/networks", json={"cidr": "not-a-cidr"}).status_code == 422
    client.post("/api/ipam/networks", json={"cidr": "10.1.0.0/16"})
    resp = client.post("/api/ipam/networks", json={"cidr": "10.1.5.0/24"})
    assert resp.status_code == 409


def test_ip_must_belong_to_network(client):
    net_id = client.post("/api/ipam/networks", json={"cidr": "10.2.0.0/24"}).json()["id"]
    resp = client.post(f"/api/ipam/networks/{net_id}/ips", json={"address": "192.168.1.1"})
    assert resp.status_code == 422


def test_next_free_ip_skips_taken(client):
    net_id = client.post("/api/ipam/networks", json={"cidr": "10.3.0.0/29"}).json()["id"]
    client.post(f"/api/ipam/networks/{net_id}/ips", json={"address": "10.3.0.1"})
    resp = client.post(f"/api/ipam/networks/{net_id}/next-ip", json={"hostname": "auto1"})
    assert resp.status_code == 201
    assert resp.json()["address"] == "10.3.0.2"


def test_next_ip_exhaustion(client):
    net_id = client.post("/api/ipam/networks", json={"cidr": "10.4.0.0/30"}).json()["id"]
    # /30 has 2 usable hosts
    assert client.post(f"/api/ipam/networks/{net_id}/next-ip", json={}).status_code == 201
    assert client.post(f"/api/ipam/networks/{net_id}/next-ip", json={}).status_code == 201
    assert client.post(f"/api/ipam/networks/{net_id}/next-ip", json={}).status_code == 409


def test_subnet_split(client):
    net_id = client.post("/api/ipam/networks", json={"cidr": "172.16.0.0/24"}).json()["id"]
    resp = client.post(f"/api/ipam/networks/{net_id}/split", json={"new_prefix": 26})
    assert resp.status_code == 200
    children = resp.json()
    assert [c["cidr"] for c in children] == [
        "172.16.0.0/26", "172.16.0.64/26", "172.16.0.128/26", "172.16.0.192/26",
    ]
    assert all(c["parent_id"] == net_id for c in children)
