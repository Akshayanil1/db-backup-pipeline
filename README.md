# Automated Database Backup & Offsite Sync Pipeline

A standalone service that securely dumps databases, compresses them, encrypts the archives, and logs the status via Redis and a FastAPI endpoint.

## Architecture

```
┌─────────────┐     ┌──────────────┐     ┌─────────┐     ┌─────────┐
│  Worker     │────▶│  Processor   │────▶│  Redis  │◀────│  API    │
│  (dump DB)  │     │  (gzip+GPG)  │     │ (state) │     │(FastAPI)│
└─────────────┘     └──────────────┘     └─────────┘     └─────────┘
```

- **Worker Loop**: Executes `mysqldump` or `pg_dump` on a target database
- **Processor**: Compresses SQL files with gzip and encrypts using GPG
- **Redis**: Tracks backup state (timestamps, status, file sizes)
- **API**: FastAPI endpoints to trigger backups and check health

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your database credentials
```

### 3. Run

**API Server:**
```bash
python api.py
```

**Manual Backup:**
```bash
python backup_worker.py
```

**Background Loop:**
```bash
./deploy.sh loop
```

**Cron Job (daily at 2 AM):**
```bash
./deploy.sh cron
```

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | API info and available endpoints |
| GET | `/health` | Redis connectivity and last backup status |
| GET | `/status` | Detailed backup statistics |
| GET | `/history` | Recent backup history |
| POST | `/backup` | Trigger a manual backup |
| POST | `/reset` | Reset all statistics |

### Example: Trigger Backup

```bash
curl -X POST http://localhost:8000/backup
```

### Example: Check Status

```bash
curl http://localhost:8000/status
```

## Deployment

### Docker

```bash
./deploy.sh docker
docker-compose up -d
```

### Background Loop

```bash
./deploy.sh loop    # Start
./deploy.sh stop    # Stop
./deploy.sh status  # Check status
```

### Cron

```bash
./deploy.sh cron         # Install
./deploy.sh cron-remove  # Remove
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `DB_TYPE` | `mysql` | Database type: `mysql` or `postgresql` |
| `DB_HOST` | `localhost` | Database host |
| `DB_PORT` | `3306` | Database port |
| `DB_USER` | `root` | Database user |
| `DB_PASSWORD` | | Database password |
| `DB_NAME` | | Database name (required) |
| `BACKUP_DIR` | `./backups` | Backup output directory |
| `GPG_RECIPIENT` | | GPG recipient (uses symmetric encryption if empty) |
| `REDIS_HOST` | `localhost` | Redis host |
| `REDIS_PORT` | `6379` | Redis port |
| `API_PORT` | `8000` | FastAPI server port |
| `BACKUP_INTERVAL` | `86400` | Backup interval in seconds (loop mode) |

## Backup Pipeline

1. **Dump**: Execute `mysqldump`/`pg_dump` to create SQL file
2. **Compress**: gzip compression (typically 60-80% size reduction)
3. **Encrypt**: GPG encryption (AES256 symmetric or recipient-based)
4. **Log**: Record status, timestamp, and file size in Redis

## License

MIT
