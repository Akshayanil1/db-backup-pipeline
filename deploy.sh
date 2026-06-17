#!/usr/bin/env bash
# Deployment script for DB Backup Pipeline
# Supports: Cron scheduling, Docker, or continuous loop mode

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_DIR="${SCRIPT_DIR}/logs"
PID_FILE="${SCRIPT_DIR}/.backup_worker.pid"

mkdir -p "$LOG_DIR"

usage() {
    cat <<EOF
Usage: $0 <command>

Commands:
    install       Install Python dependencies
    cron          Install cron job (every night at 2 AM)
    cron-remove   Remove cron job
    loop          Run as continuous background loop
    stop          Stop background loop
    status        Show if loop is running
    docker        Generate docker-compose.yml
    help          Show this help

Environment Variables:
    DB_TYPE         mysql or postgresql (default: mysql)
    DB_HOST         Database host (default: localhost)
    DB_PORT         Database port (default: 3306)
    DB_USER         Database user (default: root)
    DB_PASSWORD     Database password
    DB_NAME         Database name (required)
    BACKUP_DIR      Backup output directory (default: ./backups)
    GPG_RECIPIENT   GPG recipient for encryption (optional, uses symmetric if empty)
    REDIS_HOST      Redis host (default: localhost)
    REDIS_PORT      Redis port (default: 6379)
    BACKUP_INTERVAL Interval in seconds for loop mode (default: 86400 = 24h)
    API_PORT        FastAPI port (default: 8000)

EOF
}

install_deps() {
    echo "Installing Python dependencies..."
    pip install -r "${SCRIPT_DIR}/requirements.txt"
    echo "Dependencies installed."
}

install_cron() {
    local interval="${BACKUP_INTERVAL:-86400}"
    local cron_entry="0 2 * * * cd ${SCRIPT_DIR} && /usr/bin/python3 ${SCRIPT_DIR}/backup_worker.py >> ${LOG_DIR}/backup_\$(date +\\%Y\\m\\%d).log 2>&1"

    # Remove existing entry if present
    crontab -l 2>/dev/null | grep -v "backup_worker.py" | crontab - 2>/dev/null || true

    # Add new entry
    (crontab -l 2>/dev/null; echo "$cron_entry") | crontab -

    echo "Cron job installed: runs daily at 2:00 AM"
    echo "To customize interval, use: $0 loop"
}

remove_cron() {
    crontab -l 2>/dev/null | grep -v "backup_worker.py" | crontab - 2>/dev/null || true
    echo "Cron job removed."
}

run_loop() {
    local interval="${BACKUP_INTERVAL:-86400}"

    if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
        echo "Loop already running (PID: $(cat "$PID_FILE"))"
        return 1
    fi

    echo "Starting backup loop (interval: ${interval}s)..."
    nohup bash -c "
        while true; do
            cd ${SCRIPT_DIR}
            python3 ${SCRIPT_DIR}/backup_worker.py >> ${LOG_DIR}/backup_\$(date +%Y%m%d).log 2>&1
            sleep ${interval}
        done
    " &

    echo $! > "$PID_FILE"
    echo "Loop started (PID: $!)"
}

stop_loop() {
    if [ -f "$PID_FILE" ]; then
        local pid
        pid=$(cat "$PID_FILE")
        if kill -0 "$pid" 2>/dev/null; then
            kill "$pid"
            rm -f "$PID_FILE"
            echo "Loop stopped (PID: $pid)"
        else
            rm -f "$PID_FILE"
            echo "PID file existed but process was not running. Cleaned up."
        fi
    else
        echo "No loop is running."
    fi
}

show_status() {
    if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
        echo "Loop is RUNNING (PID: $(cat "$PID_FILE"))"
    else
        echo "Loop is NOT running"
    fi

    if command -v crontab &>/dev/null; then
        local cron_entry
        cron_entry=$(crontab -l 2>/dev/null | grep "backup_worker.py" || true)
        if [ -n "$cron_entry" ]; then
            echo "Cron job: ACTIVE"
            echo "  $cron_entry"
        else
            echo "Cron job: NOT INSTALLED"
        fi
    fi
}

generate_docker() {
    cat > "${SCRIPT_DIR}/docker-compose.yml" <<'YAML'
version: '3.8'

services:
  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    volumes:
      - redis_data:/data

  api:
    build: .
    ports:
      - "8000:8000"
    environment:
      - REDIS_HOST=redis
      - DB_TYPE=${DB_TYPE:-mysql}
      - DB_HOST=${DB_HOST:-host.docker.internal}
      - DB_PORT=${DB_PORT:-3306}
      - DB_USER=${DB_USER:-root}
      - DB_PASSWORD=${DB_PASSWORD:-}
      - DB_NAME=${DB_NAME:-}
      - GPG_RECIPIENT=${GPG_RECIPIENT:-}
    depends_on:
      - redis
    volumes:
      - ./backups:/app/backups

  worker:
    build: .
    command: python3 backup_worker.py
    environment:
      - REDIS_HOST=redis
      - DB_TYPE=${DB_TYPE:-mysql}
      - DB_HOST=${DB_HOST:-host.docker.internal}
      - DB_PORT=${DB_PORT:-3306}
      - DB_USER=${DB_USER:-root}
      - DB_PASSWORD=${DB_PASSWORD:-}
      - DB_NAME=${DB_NAME:-}
      - GPG_RECIPIENT=${GPG_RECIPIENT:-}
      - BACKUP_INTERVAL=${BACKUP_INTERVAL:-86400}
    depends_on:
      - redis
    volumes:
      - ./backups:/app/backups
    restart: unless-stopped

volumes:
  redis_data:
YAML

    cat > "${SCRIPT_DIR}/Dockerfile" <<'DOCKERFILE'
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    mariadb-client \
    postgresql-client \
    gnupg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY *.py .

RUN mkdir -p /app/backups

CMD ["python3", "api.py"]
DOCKERFILE

    echo "Generated docker-compose.yml and Dockerfile"
    echo "Run with: docker-compose up -d"
}

case "${1:-help}" in
    install)      install_deps ;;
    cron)         install_cron ;;
    cron-remove)  remove_cron ;;
    loop)         run_loop ;;
    stop)         stop_loop ;;
    status)       show_status ;;
    docker)       generate_docker ;;
    help|*)       usage ;;
esac
