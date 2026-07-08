# NetX — Unified Network Management & DDI Platform

NetX combines, in one application, the capability areas of three major
network-management products:

| Product inspiration | Capability area | NetX module |
|---|---|---|
| **SolarWinds** (NPM/NCM) | Network monitoring, SNMP polling, alerting, config backup & compliance | Monitoring, Alerts, Config Management |
| **Infoblox** (NIOS) | DNS, DHCP, IPAM — the DDI triad | DNS, DHCP, IPAM |
| **NetBrain** | Automated discovery, topology mapping & design, path analysis | Discovery, Topology |

Everything is integrated: discovery populates the device inventory, IPAM,
and the topology map in one pass; DHCP leases are mirrored into IPAM
automatically; DNS A-records can auto-create their PTR records (reverse
zones included); monitoring drives device status shown on the topology.

## Features

- **Device inventory** — CRUD, sites, roles, vendor/model/OS tracking
- **Discovery** — ICMP ping sweep, optional SNMP system probe (pysnmp),
  plus a deterministic *simulated lab mode* that generates a realistic
  three-tier network (core / distribution / access) so the whole platform
  is demonstrable with zero live gear
- **SNMP monitoring** — per-device CPU / memory / interface / availability
  metrics, live via SNMP when available, simulated otherwise
- **Alerting** — threshold rules (default set included), auto-raise and
  auto-clear, acknowledge workflow
- **IPAM** — networks with overlap detection, utilization, next-free-IP
  allocation, subnet splitting, conflict detection (same IP, different MAC)
- **DNS** — forward & reverse zones, A/AAAA/CNAME/MX/TXT/NS/PTR/SRV records,
  record validation (CNAME coexistence, address syntax), automatic serial
  bumping, auto-PTR creation, **BIND zone-file export**
- **DHCP** — scopes, pools, static reservations, a real lease engine
  (renewal, reservation priority, requested-IP honoring, exhaustion,
  expiry), **ISC dhcpd.conf and Kea JSON export**
- **Config management** — versioned config snapshots with SHA-256 dedup,
  unified diff between versions, regex-based compliance policies and audit
- **Topology** — auto-built map from discovery, manual design (add/move/
  delete nodes and links), Dijkstra shortest-path with down-link avoidance
- **Dashboard** — single-page web UI (no build step) with all modules,
  draggable SVG topology canvas, and one-click discovery/polling

## Quick start

```bash
pip install -r requirements.txt
uvicorn netx.main:app --reload
```

- Dashboard: http://localhost:8000/
- Interactive API docs (OpenAPI): http://localhost:8000/docs

Click **Discover** in the header and accept the default CIDR to generate the
simulated lab, then **Poll now** to collect metrics and exercise alerting.

### Live-network operations (optional)

Install the optional integrations to work against real devices:

```bash
pip install pysnmp        # SNMP discovery probe + polling
```

Discovery methods: `simulated` (lab), `icmp` (ping sweep), `snmp`
(sweep + SNMP probe), `auto` (snmp if pysnmp present, else icmp).

## API overview

| Area | Endpoints (prefix `/api`) |
|---|---|
| Inventory | `GET/POST /devices`, `GET/PATCH/DELETE /devices/{id}` |
| Discovery | `POST /discovery/run`, `GET /discovery/jobs` |
| Monitoring | `POST /monitoring/poll`, `GET /monitoring/metrics`, `GET/POST/DELETE /monitoring/rules`, `GET /monitoring/alerts`, `POST /monitoring/alerts/{id}/ack\|clear` |
| IPAM | `GET/POST /ipam/networks`, `POST /ipam/networks/{id}/next-ip`, `POST /ipam/networks/{id}/split`, `GET/POST /ipam/networks/{id}/ips` |
| DNS | `GET/POST /dns/zones`, `GET/POST /dns/zones/{id}/records`, `GET /dns/zones/{id}/export` (BIND) |
| DHCP | `GET/POST /dhcp/scopes`, `.../reservations`, `.../leases`, `POST /dhcp/leases/{id}/release`, `GET /dhcp/export?format=isc\|kea` |
| Config | `POST /config/devices/{id}/backup`, `.../snapshots`, `GET /config/diff`, `GET/POST /config/policies`, `GET /config/audit` |
| Topology | `GET /topology/graph`, `POST /topology/nodes\|links`, `PATCH /topology/nodes/{id}/position`, `POST /topology/path` |
| Dashboard | `GET /dashboard/summary`, `GET /health` |

## Development

```bash
pip install -r requirements.txt
pytest            # 40+ tests across all modules
```

Storage is SQLite by default (`netx.db` in the working directory); point
`NETX_DATABASE_URL` at PostgreSQL/MySQL for production use.

## Architecture

```
netx/
  main.py         FastAPI app, router wiring, static hosting
  database.py     engine/session, env-configurable DB URL
  models.py       SQLAlchemy models for all modules
  schemas.py      Pydantic request/response schemas
  services/       business logic (ipam, dns, dhcp, discovery, snmp,
                  monitoring, config_mgmt, topology)
  api/            REST routers per module
  static/         no-build single-page dashboard (vanilla JS + SVG)
tests/            pytest suite exercising every module end-to-end
```
