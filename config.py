import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    # SofaScore API v1 (no hardcoded secrets; override via env vars)
    base_url: str = os.getenv("FOOTBALL_API_BASE_URL", "https://api.sofascore.com/api/v1").rstrip("/")
    api_key: str = os.getenv("FOOTBALL_API_KEY", "")
    api_key_header: str = os.getenv("FOOTBALL_API_KEY_HEADER", "X-API-Key")
    timezone: str = os.getenv("TZ", "Europe/Istanbul")

    # Excel & storage paths
    excel_path: str = os.getenv("EXCEL_FILE_PATH", "data/football_final.xlsx")
    backup_dir: str = os.getenv("BACKUP_DIR", "backups")
    log_dir: str = os.getenv("LOG_DIR", "logs")
    lock_path: str = os.getenv("LOCK_FILE_PATH", "data/.updater.lock")
    state_path: str = os.getenv("STATE_FILE_PATH", "data/sync_state.json")

    # Rate limits & retries
    request_delay_sec: float = float(os.getenv("API_REQUEST_DELAY_SEC", "1.2"))
    request_timeout_sec: int = int(os.getenv("API_TIMEOUT_SEC", "20"))
    max_retries: int = int(os.getenv("API_MAX_RETRIES", "3"))
    backoff_base_sec: float = float(os.getenv("API_BACKOFF_BASE_SEC", "2.0"))
    max_backups: int = int(os.getenv("MAX_BACKUPS", "72"))

    # Scope: 6 leagues from About sheet (uniqueTournament IDs in SofaScore)
    # 17: Premier League, 8: LaLiga, 35: Bundesliga, 23: Serie A, 34: Ligue 1, 52: Super Lig
    allowed_tournament_ids: tuple = field(
        default_factory=lambda: tuple(
            int(x.strip())
            for x in os.getenv("ALLOWED_TOURNAMENT_IDS", "17,8,35,23,34,52").split(",")
            if x.strip().isdigit()
        )
    )

    # Historical cutoff: never delete/modify historical data on or before this cutoff when syncing
    historical_cutoff_date: str = os.getenv("HISTORICAL_CUTOFF_DATE", "2026-12-27")

    # Optional S3/cloud mirror (disabled unless bucket env is provided)
    s3_bucket: str = os.getenv("CLOUD_S3_BUCKET", "")
    s3_prefix: str = os.getenv("CLOUD_S3_PREFIX", "football-updater").strip("/")


SETTINGS = Settings()
