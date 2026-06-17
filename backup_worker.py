#!/usr/bin/env python3
"""Database backup worker with compression and encryption.

This module handles:
- Database dumps (MySQL/PostgreSQL)
- gzip compression
- GPG encryption
"""

import subprocess
import gzip
import os
import sys
import logging
from pathlib import Path
from datetime import datetime
from typing import Optional

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)


class BackupWorker:
    """Worker that performs database dumps, compression, and encryption."""

    def __init__(
        self,
        db_type: str = "mysql",
        db_host: str = "localhost",
        db_port: int = 3306,
        db_user: str = "root",
        db_password: str = "",
        db_name: str = "",
        backup_dir: str = "./backups",
        gpg_recipient: Optional[str] = None,
    ):
        self.db_type = db_type.lower()
        self.db_host = db_host
        self.db_port = db_port
        self.db_user = db_user
        self.db_password = db_password
        self.db_name = db_name
        self.backup_dir = Path(backup_dir)
        self.gpg_recipient = gpg_recipient
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def _build_dump_command(self, output_path: str) -> list[str]:
        """Build the database dump command."""
        if self.db_type == "mysql":
            cmd = [
                "mysqldump",
                f"--host={self.db_host}",
                f"--port={self.db_port}",
                f"--user={self.db_user}",
                f"--password={self.db_password}",
                "--single-transaction",
                "--routines",
                "--triggers",
                self.db_name,
            ]
        elif self.db_type == "postgresql":
            cmd = [
                "pg_dump",
                f"--host={self.db_host}",
                f"--port={self.db_port}",
                f"--username={self.db_user}",
                f"--dbname={self.db_name}",
                "--no-password",
                "--format=plain",
            ]
        else:
            raise ValueError(f"Unsupported database type: {self.db_type}")

        return cmd

    def dump_database(self, output_path: str) -> bool:
        """Execute database dump and save to file."""
        cmd = self._build_dump_command(output_path)

        env = os.environ.copy()
        if self.db_type == "postgresql":
            env["PGPASSWORD"] = self.db_password

        logger.info(f"Starting {self.db_type} dump for database: {self.db_name}")

        try:
            with open(output_path, "w") as f:
                result = subprocess.run(
                    cmd,
                    stdout=f,
                    stderr=subprocess.PIPE,
                    text=True,
                    env=env,
                    timeout=3600,
                )

            if result.returncode != 0:
                logger.error(f"Dump failed: {result.stderr}")
                return False

            file_size = os.path.getsize(output_path)
            logger.info(f"Dump completed: {output_path} ({file_size} bytes)")
            return True

        except subprocess.TimeoutExpired:
            logger.error("Dump timed out after 1 hour")
            return False
        except Exception as e:
            logger.error(f"Dump failed with exception: {e}")
            return False

    def compress_file(self, input_path: str) -> str:
        """Compress file using gzip."""
        output_path = f"{input_path}.gz"
        logger.info(f"Compressing: {input_path}")

        try:
            with open(input_path, "rb") as f_in:
                with gzip.open(output_path, "wb") as f_out:
                    while chunk := f_in.read(8192):
                        f_out.write(chunk)

            original_size = os.path.getsize(input_path)
            compressed_size = os.path.getsize(output_path)
            ratio = (1 - compressed_size / original_size) * 100 if original_size > 0 else 0

            logger.info(f"Compression complete: {compressed_size} bytes ({ratio:.1f}% reduction)")
            os.remove(input_path)
            return output_path

        except Exception as e:
            logger.error(f"Compression failed: {e}")
            raise

    def encrypt_file(self, input_path: str) -> str:
        """Encrypt file using GPG."""
        output_path = f"{input_path}.gpg"
        logger.info(f"Encrypting: {input_path}")

        cmd = [
            "gpg",
            "--batch",
            "--yes",
            "--armor",
            "--output", output_path,
            "--encrypt",
        ]

        if self.gpg_recipient:
            cmd.extend(["--recipient", self.gpg_recipient])
        else:
            cmd.extend(["--symmetric", "--cipher-algo", "AES256"])

        try:
            result = subprocess.run(
                cmd,
                input=open(input_path, "rb").read(),
                stderr=subprocess.PIPE,
                timeout=300,
            )

            if result.returncode != 0:
                logger.error(f"Encryption failed: {result.stderr.decode()}")
                raise RuntimeError(f"GPG encryption failed: {result.stderr.decode()}")

            logger.info(f"Encryption complete: {output_path}")
            os.remove(input_path)
            return output_path

        except Exception as e:
            logger.error(f"Encryption failed: {e}")
            raise

    def run_backup(self) -> dict:
        """Execute full backup pipeline: dump -> compress -> encrypt."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base_name = f"{self.db_name}_{timestamp}"
        sql_path = str(self.backup_dir / f"{base_name}.sql")

        result = {
            "timestamp": timestamp,
            "database": self.db_name,
            "status": "failed",
            "file": None,
            "size": 0,
            "error": None,
        }

        try:
            # Step 1: Dump database
            if not self.dump_database(sql_path):
                result["error"] = "Database dump failed"
                return result

            # Step 2: Compress
            compressed_path = self.compress_file(sql_path)

            # Step 3: Encrypt
            encrypted_path = self.encrypt_file(compressed_path)

            # Record final stats
            final_size = os.path.getsize(encrypted_path)
            result["status"] = "success"
            result["file"] = encrypted_path
            result["size"] = final_size

            logger.info(f"Backup completed successfully: {encrypted_path} ({final_size} bytes)")

        except Exception as e:
            result["error"] = str(e)
            logger.error(f"Backup pipeline failed: {e}")

        return result


def create_worker_from_env() -> BackupWorker:
    """Create a BackupWorker from environment variables."""
    return BackupWorker(
        db_type=os.environ.get("DB_TYPE", "mysql"),
        db_host=os.environ.get("DB_HOST", "localhost"),
        db_port=int(os.environ.get("DB_PORT", "3306")),
        db_user=os.environ.get("DB_USER", "root"),
        db_password=os.environ.get("DB_PASSWORD", ""),
        db_name=os.environ.get("DB_NAME", ""),
        backup_dir=os.environ.get("BACKUP_DIR", "./backups"),
        gpg_recipient=os.environ.get("GPG_RECIPIENT"),
    )


if __name__ == "__main__":
    worker = create_worker_from_env()
    result = worker.run_backup()
    print(f"Backup result: {result}")
    sys.exit(0 if result["status"] == "success" else 1)
