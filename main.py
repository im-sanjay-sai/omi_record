import json
import os
import re
import uuid
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse


APP_NAME = "Omi Day Audio Archive"
DATA_DIR = Path(os.getenv("DATA_DIR", "data")).resolve()
WEBHOOK_TOKEN = os.getenv("WEBHOOK_TOKEN", "").strip()
MAX_CHUNK_BYTES = int(os.getenv("MAX_CHUNK_BYTES", str(25 * 1024 * 1024)))

app = FastAPI(title=APP_NAME)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat().replace("+00:00", "Z")


def safe_part(value: str, fallback: str = "unknown") -> str:
    value = (value or "").strip()
    if not value:
        return fallback
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value)[:120] or fallback


def wav_bytes(raw_pcm16: bytes, sample_rate: int) -> bytes:
    import io

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(raw_pcm16)
    return buffer.getvalue()


def parse_location(
    lat: Optional[float],
    lon: Optional[float],
    accuracy_m: Optional[float],
    location_time_utc: Optional[str],
    x_omi_latitude: Optional[str],
    x_omi_longitude: Optional[str],
    x_omi_accuracy_m: Optional[str],
    x_omi_location_time_utc: Optional[str],
) -> Optional[dict]:
    latitude = lat
    longitude = lon
    accuracy = accuracy_m
    timestamp = location_time_utc

    if latitude is None and x_omi_latitude:
        latitude = float(x_omi_latitude)
    if longitude is None and x_omi_longitude:
        longitude = float(x_omi_longitude)
    if accuracy is None and x_omi_accuracy_m:
        accuracy = float(x_omi_accuracy_m)
    if not timestamp and x_omi_location_time_utc:
        timestamp = x_omi_location_time_utc

    if latitude is None or longitude is None:
        return None

    return {
        "latitude": latitude,
        "longitude": longitude,
        "accuracy_m": accuracy,
        "time_utc": timestamp,
    }


def require_token(token: Optional[str], x_webhook_token: Optional[str]) -> None:
    if not WEBHOOK_TOKEN:
        return
    provided = token or x_webhook_token or ""
    if provided != WEBHOOK_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid webhook token")


def write_jsonl(path: Path, payload: dict) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, separators=(",", ":")) + "\n")


def session_dir_for(uid: str, session_id: Optional[str]) -> Path:
    now = utc_now()
    uid_part = safe_part(uid)
    day_part = now.strftime("%Y-%m-%d")
    session_part = safe_part(session_id or day_part)
    path = DATA_DIR / uid_part / day_part / session_part
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_session_manifest(session_dir: Path, uid: str, session_id: str, sample_rate: int) -> None:
    manifest_path = session_dir / "session.json"
    if manifest_path.exists():
        return
    manifest = {
        "app": APP_NAME,
        "uid": uid,
        "session_id": session_id,
        "created_at_utc": iso_now(),
        "audio_format": "pcm16le",
        "sample_rate": sample_rate,
        "channels": 1,
        "chunks_file": "chunks.jsonl",
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


@app.get("/", response_class=HTMLResponse)
async def index():
    return f"""
    <html>
      <head><title>{APP_NAME}</title></head>
      <body>
        <h1>{APP_NAME}</h1>
        <p>Status: running</p>
        <p>POST raw Omi PCM16 bytes to <code>/webhook?sample_rate=16000&amp;uid=USER_ID</code>.</p>
        <p>Stored under <code>{DATA_DIR}</code>.</p>
      </body>
    </html>
    """


@app.get("/health")
async def health():
    return {"ok": True, "app": APP_NAME, "data_dir": str(DATA_DIR)}


@app.get("/setup-status")
async def setup_status(uid: Optional[str] = None):
    return {"is_setup_completed": True, "uid": uid}


@app.get("/latest")
async def latest():
    chunks = sorted(DATA_DIR.glob("*/*/*/chunks.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not chunks:
        return {"latest": None}

    latest_file = chunks[0]
    last_line = ""
    with latest_file.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                last_line = line

    return {
        "metadata_file": str(latest_file),
        "latest": json.loads(last_line) if last_line else None,
    }


@app.post("/audio")
async def audio_alias(request: Request):
    return await receive_audio(request)


@app.post("/webhook")
async def receive_audio(
    request: Request,
    sample_rate: int = Query(..., ge=8000, le=48000),
    uid: str = Query(..., min_length=1),
    session_id: Optional[str] = Query(None),
    token: Optional[str] = Query(None),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    accuracy_m: Optional[float] = Query(None),
    location_time_utc: Optional[str] = Query(None),
    x_webhook_token: Optional[str] = Header(None),
    x_omi_latitude: Optional[str] = Header(None),
    x_omi_longitude: Optional[str] = Header(None),
    x_omi_accuracy_m: Optional[str] = Header(None),
    x_omi_location_time_utc: Optional[str] = Header(None),
):
    require_token(token, x_webhook_token)

    body = await request.body()
    if not body:
        raise HTTPException(status_code=400, detail="Empty audio body")
    if len(body) > MAX_CHUNK_BYTES:
        raise HTTPException(status_code=413, detail=f"Chunk too large: {len(body)} bytes")
    if len(body) % 2 != 0:
        raise HTTPException(status_code=400, detail="PCM16 body length must be even")

    session_key = session_id or utc_now().strftime("%Y-%m-%d")
    session_dir = session_dir_for(uid, session_key)
    write_session_manifest(session_dir, uid, session_key, sample_rate)

    now = utc_now()
    stamp = now.strftime("%Y%m%dT%H%M%S.%fZ")
    suffix = uuid.uuid4().hex[:8]
    raw_name = f"chunk_{stamp}_{suffix}.pcm"
    wav_name = f"chunk_{stamp}_{suffix}.wav"
    raw_path = session_dir / raw_name
    wav_path = session_dir / wav_name

    raw_path.write_bytes(body)
    wav_path.write_bytes(wav_bytes(body, sample_rate))

    duration_seconds = len(body) / (sample_rate * 2)
    location = parse_location(
        lat,
        lon,
        accuracy_m,
        location_time_utc,
        x_omi_latitude,
        x_omi_longitude,
        x_omi_accuracy_m,
        x_omi_location_time_utc,
    )
    metadata = {
        "received_at_utc": now.isoformat().replace("+00:00", "Z"),
        "uid": uid,
        "session_id": session_key,
        "sample_rate": sample_rate,
        "channels": 1,
        "format": "pcm16le",
        "bytes": len(body),
        "duration_seconds": round(duration_seconds, 3),
        "raw_file": raw_name,
        "wav_file": wav_name,
        "location": location,
        "remote_addr": request.client.host if request.client else None,
        "content_type": request.headers.get("content-type"),
    }
    write_jsonl(session_dir / "chunks.jsonl", metadata)

    return {
        "ok": True,
        "stored": {
            "raw_file": str(raw_path),
            "wav_file": str(wav_path),
            "metadata_file": str(session_dir / "chunks.jsonl"),
        },
        "bytes": len(body),
        "duration_seconds": round(duration_seconds, 3),
        "has_location": location is not None,
    }
