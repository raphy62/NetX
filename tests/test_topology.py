def _node(client, label, kind="switch", x=0, y=0):
    return client.post("/api/topology/nodes", json={
        "label": label, "kind": kind, "x": x, "y": y}).json()


def _link(client, a, b, **kw):
    return client.post("/api/topology/links", json={
        "a_node_id": a["id"], "b_node_id": b["id"], **kw}).json()


def test_design_crud_and_graph(client):
    r1 = _node(client, "r1", "router")
    s1 = _node(client, "s1")
    _link(client, r1, s1, a_if="Gi0/0", b_if="Gi0/1")

    graph = client.get("/api/topology/graph").json()
    assert len(graph["nodes"]) == 2 and len(graph["links"]) == 1

    moved = client.patch(f"/api/topology/nodes/{r1['id']}/position",
                         json={"x": 120, "y": 80}).json()
    assert (moved["x"], moved["y"]) == (120, 80)

    # Deleting a node removes its links too.
    client.delete(f"/api/topology/nodes/{r1['id']}")
    graph = client.get("/api/topology/graph").json()
    assert len(graph["nodes"]) == 1 and len(graph["links"]) == 0


def test_link_validation(client):
    n = _node(client, "solo")
    resp = client.post("/api/topology/links", json={
        "a_node_id": n["id"], "b_node_id": n["id"]})
    assert resp.status_code == 422
    resp = client.post("/api/topology/links", json={
        "a_node_id": n["id"], "b_node_id": 9999})
    assert resp.status_code == 422


def test_shortest_path(client):
    a = _node(client, "a")
    b = _node(client, "b")
    c = _node(client, "c")
    d = _node(client, "d")
    _link(client, a, b)
    _link(client, b, d)
    _link(client, a, c)
    _link(client, c, d)
    _link(client, a, d)  # direct shortcut

    result = client.post("/api/topology/path", json={
        "src_node_id": a["id"], "dst_node_id": d["id"]}).json()
    assert result["found"] is True
    assert result["total_hops"] == 1
    assert [h["label"] for h in result["hops"]] == ["a", "d"]


def test_path_ignores_down_links_and_reports_unreachable(client):
    a = _node(client, "x1")
    b = _node(client, "x2")
    _link(client, a, b, status="down")
    result = client.post("/api/topology/path", json={
        "src_node_id": a["id"], "dst_node_id": b["id"]}).json()
    assert result["found"] is False

    isolated = _node(client, "island")
    result = client.post("/api/topology/path", json={
        "src_node_id": a["id"], "dst_node_id": isolated["id"]}).json()
    assert result["found"] is False


def test_discovered_path_across_lab(client):
    client.post("/api/discovery/run", json={
        "target": "10.30.0.0/24", "method": "simulated", "site": "path"})
    graph = client.get("/api/topology/graph").json()
    by_label = {n["label"]: n for n in graph["nodes"]}
    fw = by_label["path-edge-fw1"]
    acc = by_label["path-acc-sw1"]
    result = client.post("/api/topology/path", json={
        "src_node_id": fw["id"], "dst_node_id": acc["id"]}).json()
    assert result["found"] is True
    assert 2 <= result["total_hops"] <= 3  # fw -> core -> dist -> access
