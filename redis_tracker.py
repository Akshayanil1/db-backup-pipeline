#!/usr/bin/env python3
"""Redis-based backup state tracker.

Tracks backup status, timestamps, file sizes, and history.
"""

import json
import os
from datetime import datetime
from typing import Optional

import redis


class RedisTracker:
    """Tracks backup state using Redis."""

    KEY_PREFIX = "db_backup"
    LAST_STATUS = f"{KEY_PREFIX}:last_status"
    LAST_TIMESTAMP = f"{KEY_PREFIX}:last_timestamp"
    LAST_FILE = f"{KEY_PREFIX}:last_file"
    LAST_SIZE = f"{KEY_PREFIX}:last_size"
    LAST_ERROR = f"{KEY_PREFIX}:last_error"
    HISTORY = f"{KEY_PREFIX}:history"
    STATS_TOTAL = f"{KEY_PREFIX}:stats:total"
    STATS_SUCCESS = f"{KEY_PREFIX}:stats:success"
    STATS_FAILED = f"{KEY_PREFIX}:stats:failed"

    MAX_HISTORY = 100

    def __init__(
        self,
        host: str = "localhost",
        port: int = 6379,
        db: int = 0,
        password: Optional[str] = None,
    ):
        self.redis = redis.Redis(
            host=host,
            port=port,
            db=db,
            password=password,
            decode_responses=True,
        )

    def ping(self) -> bool:
        """Check if Redis is reachable."""
        try:
            return self.redis.ping()
        except redis.ConnectionError:
            return False

    def record_success(self, result: dict) -> None:
        """Record a successful backup."""
        pipe = self.redis.pipeline()

        pipe.set(self.LAST_STATUS, "success")
        pipe.set(self.LAST_TIMESTAMP, result.get("timestamp", datetime.now().isoformat()))
        pipe.set(self.LAST_FILE, result.get("file", ""))
        pipe.set(self.LAST_SIZE, result.get("size", 0))
        pipe.delete(self.LAST_ERROR)

        pipe.incr(self.STATS_TOTAL)
        pipe.incr(self.STATS_SUCCESS)

        history_entry = json.dumps({
            "timestamp": result.get("timestamp"),
            "status": "success",
            "file": result.get("file"),
            "size": result.get("size"),
        })
        pipe.lpush(self.HISTORY, history_entry)
        pipe.ltrim(self.HISTORY, 0, self.MAX_HISTORY - 1)

        pipe.execute()

    def record_failure(self, result: dict) -> None:
        """Record a failed backup."""
        pipe = self.redis.pipeline()

        pipe.set(self.LAST_STATUS, "failed")
        pipe.set(self.LAST_TIMESTAMP, result.get("timestamp", datetime.now().isoformat()))
        pipe.set(self.LAST_ERROR, result.get("error", "Unknown error"))

        pipe.incr(self.STATS_TOTAL)
        pipe.incr(self.STATS_FAILED)

        history_entry = json.dumps({
            "timestamp": result.get("timestamp"),
            "status": "failed",
            "error": result.get("error"),
        })
        pipe.lpush(self.HISTORY, history_entry)
        pipe.ltrim(self.HISTORY, 0, self.MAX_HISTORY - 1)

        pipe.execute()

    def get_status(self) -> dict:
        """Get current backup status."""
        return {
            "last_status": self.redis.get(self.LAST_STATUS) or "never_run",
            "last_timestamp": self.redis.get(self.LAST_TIMESTAMP),
            "last_file": self.redis.get(self.LAST_FILE),
            "last_size": int(self.redis.get(self.LAST_SIZE) or 0),
            "last_error": self.redis.get(self.LAST_ERROR),
            "total_backups": int(self.redis.get(self.STATS_TOTAL) or 0),
            "successful_backups": int(self.redis.get(self.STATS_SUCCESS) or 0),
            "failed_backups": int(self.redis.get(self.STATS_FAILED) or 0),
        }

    def get_history(self, limit: int = 20) -> list[dict]:
        """Get recent backup history."""
        raw = self.redis.lrange(self.HISTORY, 0, limit - 1)
        return [json.loads(entry) for entry in raw]

    def clear_history(self) -> None:
        """Clear all backup history and stats."""
        pipe = self.redis.pipeline()
        pipe.delete(
            self.LAST_STATUS,
            self.LAST_TIMESTAMP,
            self.LAST_FILE,
            self.LAST_SIZE,
            self.LAST_ERROR,
            self.HISTORY,
            self.STATS_TOTAL,
            self.STATS_SUCCESS,
            self.STATS_FAILED,
        )
        pipe.execute()


def create_tracker_from_env() -> RedisTracker:
    """Create a RedisTracker from environment variables."""
    return RedisTracker(
        host=os.environ.get("REDIS_HOST", "localhost"),
        port=int(os.environ.get("REDIS_PORT", "6379")),
        db=int(os.environ.get("REDIS_DB", "0")),
        password=os.environ.get("REDIS_PASSWORD"),
    )


if __name__ == "__main__":
    tracker = create_tracker_from_env()

    if tracker.ping():
        print("Redis connection: OK")
        status = tracker.get_status()
        print(f"Current status: {json.dumps(status, indent=2)}")
    else:
        print("Redis connection: FAILED")
