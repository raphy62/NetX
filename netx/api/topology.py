"""Topology endpoints: graph, node/link design CRUD, path calculation."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from netx import schemas
from netx.database import get_db
from netx.models import TopoLink, TopoNode
from netx.services import topology

router = APIRouter(prefix="/api/topology", tags=["topology"])


@router.get("/graph", response_model=schemas.TopologyGraph)
def get_graph(db: Session = Depends(get_db)):
    nodes, links = topology.get_graph(db)
    return {"nodes": nodes, "links": links}


@router.post("/nodes", response_model=schemas.TopoNodeOut, status_code=201)
def create_node(payload: schemas.TopoNodeIn, db: Session = Depends(get_db)):
    node = TopoNode(**payload.model_dump())
    db.add(node)
    db.commit()
    return node


@router.patch("/nodes/{node_id}/position", response_model=schemas.TopoNodeOut)
def move_node(node_id: int, payload: schemas.TopoNodePosition, db: Session = Depends(get_db)):
    node = db.get(TopoNode, node_id)
    if node is None:
        raise HTTPException(404, "node not found")
    node.x, node.y = payload.x, payload.y
    db.commit()
    return node


@router.delete("/nodes/{node_id}", status_code=204)
def delete_node(node_id: int, db: Session = Depends(get_db)):
    node = db.get(TopoNode, node_id)
    if node is None:
        raise HTTPException(404, "node not found")
    _, links = topology.get_graph(db)
    for link in links:
        if node_id in (link.a_node_id, link.b_node_id):
            db.delete(link)
    db.delete(node)
    db.commit()


@router.post("/links", response_model=schemas.TopoLinkOut, status_code=201)
def create_link(payload: schemas.TopoLinkIn, db: Session = Depends(get_db)):
    for node_id in (payload.a_node_id, payload.b_node_id):
        if db.get(TopoNode, node_id) is None:
            raise HTTPException(422, f"node {node_id} does not exist")
    if payload.a_node_id == payload.b_node_id:
        raise HTTPException(422, "link endpoints must differ")
    link = TopoLink(**payload.model_dump())
    db.add(link)
    db.commit()
    return link


@router.delete("/links/{link_id}", status_code=204)
def delete_link(link_id: int, db: Session = Depends(get_db)):
    link = db.get(TopoLink, link_id)
    if link is None:
        raise HTTPException(404, "link not found")
    db.delete(link)
    db.commit()


@router.post("/path", response_model=schemas.PathResult)
def calculate_path(payload: schemas.PathRequest, db: Session = Depends(get_db)):
    result = topology.shortest_path(db, payload.src_node_id, payload.dst_node_id)
    if result is None:
        return {"found": False, "hops": [], "links": [], "total_hops": 0}
    nodes, links = result
    return {"found": True, "hops": nodes, "links": links, "total_hops": len(links)}
