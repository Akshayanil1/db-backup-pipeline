#!/usr/bin/env python3
"""FastAPI endpoint for backup management.

Provides:
- Manual backup trigger
- Health/status check
- Backup history
"""

import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from backup_worker import BackupWorker, create_worker_from_env
from redis_tracker import RedisTracker, create_tracker_from_env


tracker: RedisTracker = None
worker: BackupWorker = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize resources on startup."""
    global tracker, worker
    tracker = create_tracker_from_env()
    worker = create_worker_from_env()
    yield


app = FastAPI(
    title="DB Backup Pipeline API",
    description="Automated database backup with compression and encryption",
    version="1.0.0",
    lifespan=lifespan,
)


def run_backup_background():
    """Run backup in background thread and update Redis."""
    result = worker.run_backup()
    if result["status"] == "success":
        tracker.record_success(result)
    else:
        tracker.record_failure(result)


@app.get("/")
def root():
    """Root endpoint with API info."""
    return {
        "service": "DB Backup Pipeline",
        "version": "1.0.0",
        "endpoints": {
            "/health": "Check Redis connectivity and last backup status",
            "/status": "Get detailed backup status and statistics",
            "/history": "Get recent backup history",
            "/backup": "Trigger a manual backup",
        },
    }


@app.get("/health")
def health_check():
    """Health check endpoint."""
    redis_ok = tracker.ping()
    status = tracker.get_status()

    return {
        "redis": "connected" if redis_ok else "disconnected",
        "last_backup_status": status["last_status"],
        "last_timestamp": status["last_timestamp"],
        "healthy": redis_ok and status["last_status"] != "failed",
    }


@app.get("/status")
def get_status():
    """Get detailed backup status."""
    if not tracker.ping():
        raise HTTPException(status_code=503, detail="Redis not available")

    return tracker.get_status()


@app.get("/history")
def get_history(limit: int = 20):
    """Get backup history."""
    if not tracker.ping():
        raise HTTPException(status_code=503, detail="Redis not available")

    return {"history": tracker.get_history(limit)}


@app.post("/backup")
def trigger_backup():
    """Trigger a manual backup."""
    if not tracker.ping():
        raise HTTPException(status_code=503, detail="Redis not available")

    thread = threading.Thread(target=run_backup_background, daemon=True)
    thread.start()

    return {
        "message": "Backup triggered",
        "status": "started",
        "note": "Check /status for completion",
    }


@app.post("/reset")
def reset_stats():
    """Reset all backup statistics."""
    if not tracker.ping():
        raise HTTPException(status_code=503, detail="Redis not available")

    tracker.clear_history()
    return {"message": "Statistics reset"}


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("API_PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
