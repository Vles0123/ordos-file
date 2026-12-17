"""Chain verification, portable audit export and file integrity checks."""
from __future__ import annotations

from fastapi import APIRouter, Request, Response

from .business import text
from .config import Settings
from .objects import hash_file, object_path
from .store import DB, Row, canonical, columns, now, verify_audit, workspace

router = APIRouter(prefix="/api/audit")


def check_objects(db: DB, cfg: Settings) -> Row:
    bad_versions, bad_deliveries = [], []
    checked = {}

    def good(sha: str) -> bool:
        if sha not in checked:
            checked[sha] = hash_file(object_path(cfg, sha)) == sha
        return checked[sha]

    for row in db.execute("SELECT id,sha256 FROM versions"):
        if not good(row["sha256"]):
            bad_versions.append(row["id"])
    for row in db.execute("SELECT id,eml_sha256 FROM deliveries WHERE eml_sha256<>''"):
        if not good(row["eml_sha256"]):
            bad_deliveries.append(row["id"])
    bad_intake = [r["id"] for r in db.execute("SELECT id,sha256 FROM intake") if not good(r["sha256"])]
    bad_resources = [r["id"] for r in db.execute("SELECT id,sha256 FROM resources WHERE sha256<>''")
                     if not good(r["sha256"])]
    return dict(corrupt_version_ids=bad_versions, corrupt_delivery_ids=bad_deliveries,
                corrupt_intake_ids=bad_intake, corrupt_resource_ids=bad_resources)


@router.get("/verify")
def verify(request: Request, head: str = "", blobs: bool = False):
    with workspace(request, boss=True) as (db, _):
        result = verify_audit(db, text({"head": head}, "head", maximum=64))
        if blobs:
            checked = check_objects(db, request.app.state.cfg)
            result["ok"] = result["ok"] and not any(checked.values())
            result.update(checked)
        return result


@router.get("/export")
def export(request: Request):
    with workspace(request, boss=True) as (db, _):
        data = verify_audit(db)
        data.update(exported_at=now(), format="nexus.audit.v1", algorithm="SHA-256",
                    events=[columns(r) for r in db.execute("SELECT * FROM audit ORDER BY seq")])
        filename = f"nexus-audit-{data['exported_at'][:10]}-{data['head'][:12]}.json"
        return Response(canonical(data), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})
