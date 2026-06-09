import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="Competitor Intel Monitor")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

BASE = Path(__file__).parent
RAW_PATH = BASE / "github_raw.json"
SIGNALS_PATH = BASE / "signals.json"
DASHBOARD_PATH = BASE / "dashboard.html"


def parse_worry_score(text: str) -> int:
    match = re.search(r"Worry Score:\s*(\d+)/10", text)
    return int(match.group(1)) if match else 0


def load_signals() -> list[dict]:
    if not SIGNALS_PATH.exists():
        return []

    signals = json.loads(SIGNALS_PATH.read_text())

    # Pull last_updated from raw scrape timestamps
    raw = {}
    if RAW_PATH.exists():
        raw = json.loads(RAW_PATH.read_text())

    results = []
    for name, analysis in signals.items():
        scraped_at = raw.get(name, {}).get("scraped_at", "")
        results.append({
            "competitor": name,
            "worry_score": parse_worry_score(analysis),
            "analysis": analysis,
            "last_updated": scraped_at,
        })

    # Sort by worry score descending
    results.sort(key=lambda x: x["worry_score"], reverse=True)
    return results


@app.get("/")
def dashboard():
    if not DASHBOARD_PATH.exists():
        raise HTTPException(status_code=404, detail="dashboard.html not found")
    return FileResponse(DASHBOARD_PATH)


@app.get("/api/signals")
def get_signals():
    return JSONResponse(load_signals())


@app.post("/api/refresh")
def refresh():
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}

    result = subprocess.run(
        [sys.executable, "github_scraper.py"],
        capture_output=True, text=True, cwd=BASE, env=env
    )
    if result.returncode != 0:
        raise HTTPException(status_code=500, detail=f"Scraper failed: {result.stderr[:300]}")

    result = subprocess.run(
        [sys.executable, "analyzer.py"],
        capture_output=True, text=True, cwd=BASE, env=env
    )
    if result.returncode != 0:
        raise HTTPException(status_code=500, detail=f"Analyzer failed: {result.stderr[:300]}")

    return {"status": "ok", "signals": load_signals()}
