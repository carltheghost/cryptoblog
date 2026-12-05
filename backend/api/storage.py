import hashlib
import os
from pathlib import Path
import re
import tempfile
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.config import settings
from core.models import LivingRelic, TessLinkEdge

router = APIRouter(prefix="/api/storage", tags=["storage"])
MAX_MEDIA_BYTES = 5 * 1024 * 1024
MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}


class VaultStore(BaseModel):
    field: str
    value: str


@router.post("/upload")
async def upload_media(request: Request, file: UploadFile = File(...)):
    content = await file.read(MAX_MEDIA_BYTES + 1)
    if not content:
        raise HTTPException(400, "Choose a nonempty image")
    if len(content) > MAX_MEDIA_BYTES:
        raise HTTPException(413, "Images must be 5 MiB or smaller")
    extension = (
        "png" if content.startswith(b"\x89PNG\r\n\x1a\n") else
        "jpg" if content.startswith(b"\xff\xd8\xff") else
        "gif" if content.startswith((b"GIF87a", b"GIF89a")) else
        "webp" if content[:4] == b"RIFF" and content[8:12] == b"WEBP" else None
    )
    if extension is None:
        raise HTTPException(415, "Supported image formats: PNG, JPEG, GIF, WebP")
    digest = hashlib.sha256(content).hexdigest()
    file_id = f"{digest}.{extension}"
    root = Path(settings.storage_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    # Names come from content, never from an uploaded path. Replace atomically
    # so repeated or simultaneous uploads cannot expose a partial image.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as output:
            temporary = Path(output.name)
            output.write(content)
        os.replace(temporary, root / file_id)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {
        "url": str(request.url_for("get_local_media", file_id=file_id)),
        "sha256": digest,
        "filename": Path(file.filename or "image").name,
        "size": len(content),
        "storage": "local",
        "status": "stored",
        "mode": "simulation",
    }


@router.get("/files/{file_id}")
async def get_local_media(file_id: str):
    match = re.fullmatch(r"[0-9a-f]{64}\.(png|jpg|gif|webp)", file_id)
    if not match:
        raise HTTPException(404, "Image not found")
    root = Path(settings.storage_dir).resolve()
    path = (root / file_id).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(404, "Image not found")
    return FileResponse(path, media_type=MEDIA_TYPES[match[1]], headers={
        "Cache-Control": "public, max-age=31536000, immutable",
        "X-Content-Type-Options": "nosniff",
    })


@router.post("/vault/store")
async def store_in_vault(body: VaultStore):
    field, value = body.field, body.value
    vault_hash = hashlib.sha256(f"{field}:{value}".encode()).hexdigest()
    return {
        "field": field,
        "vault_hash": vault_hash,
        "encrypted": False,
        "persistent": False,
        "status": "hash_only",
        "mode": "simulation",
    }


@router.post("/shadow-proof/{token_id}")
async def create_shadow_proof(token_id: str, session: AsyncSession = Depends(get_db)):
    result = await session.execute(select(LivingRelic).where(LivingRelic.token_id == token_id))
    relic = result.scalar_one_or_none()
    if not relic:
        raise HTTPException(404, "Relic not found")
    shadow_hash = hashlib.sha256(f"shadow:{token_id}:{datetime.utcnow().isoformat()}".encode()).hexdigest()
    relic.shadow_hash = shadow_hash
    relic.status = "shadow_proof"
    session.add(
        TessLinkEdge(
            source_type="relic",
            source_id=token_id,
            target_type="moderation",
            target_id="shadow_proof",
            edge_type="takedown",
            attributes={"hash": shadow_hash, "timestamp": datetime.utcnow().isoformat()},
        )
    )
    await session.commit()
    return {
        "token_id": token_id,
        "shadow_hash": shadow_hash,
        "status": "content_removed_proof_recorded",
    }


@router.get("/tesslink/graph")
async def get_tesslink_graph(session: AsyncSession = Depends(get_db)):
    result = await session.execute(select(TessLinkEdge).limit(50))
    edges = result.scalars().all()
    nodes = set()
    graph_edges = []
    for e in edges:
        nodes.add((e.source_type, e.source_id))
        nodes.add((e.target_type, e.target_id))
        graph_edges.append(
            {
                "source": f"{e.source_type}:{e.source_id}",
                "target": f"{e.target_type}:{e.target_id}",
                "type": e.edge_type,
                "attributes": e.attributes,
            }
        )
    return {
        "nodes": [{"id": f"{t}:{i}", "type": t, "ref": i} for t, i in nodes],
        "edges": graph_edges,
    }
