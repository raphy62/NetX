"""Topology service: graph assembly and shortest-path calculation."""
from __future__ import annotations

import heapq

from sqlalchemy import select
from sqlalchemy.orm import Session

from netx.models import TopoLink, TopoNode


def get_graph(db: Session) -> tuple[list[TopoNode], list[TopoLink]]:
    nodes = db.scalars(select(TopoNode)).all()
    links = db.scalars(select(TopoLink)).all()
    return nodes, links


def shortest_path(
    db: Session, src_id: int, dst_id: int, weight: str = "hops"
) -> tuple[list[TopoNode], list[TopoLink]] | None:
    """Dijkstra over up-links. weight: 'hops' or 'bandwidth' (prefers fat pipes)."""
    nodes, links = get_graph(db)
    node_by_id = {n.id: n for n in nodes}
    if src_id not in node_by_id or dst_id not in node_by_id:
        return None

    adjacency: dict[int, list[tuple[int, float, TopoLink]]] = {n.id: [] for n in nodes}
    for link in links:
        if link.status != "up":
            continue
        cost = 1.0 if weight == "hops" else 100000.0 / max(link.bandwidth_mbps, 1)
        adjacency[link.a_node_id].append((link.b_node_id, cost, link))
        adjacency[link.b_node_id].append((link.a_node_id, cost, link))

    dist: dict[int, float] = {src_id: 0.0}
    prev: dict[int, tuple[int, TopoLink]] = {}
    heap: list[tuple[float, int]] = [(0.0, src_id)]
    visited: set[int] = set()
    while heap:
        d, current = heapq.heappop(heap)
        if current in visited:
            continue
        visited.add(current)
        if current == dst_id:
            break
        for neighbor, cost, link in adjacency[current]:
            candidate = d + cost
            if candidate < dist.get(neighbor, float("inf")):
                dist[neighbor] = candidate
                prev[neighbor] = (current, link)
                heapq.heappush(heap, (candidate, neighbor))

    if dst_id not in dist:
        return None
    path_nodes: list[TopoNode] = [node_by_id[dst_id]]
    path_links: list[TopoLink] = []
    cursor = dst_id
    while cursor != src_id:
        parent, link = prev[cursor]
        path_links.append(link)
        path_nodes.append(node_by_id[parent])
        cursor = parent
    path_nodes.reverse()
    path_links.reverse()
    return path_nodes, path_links
