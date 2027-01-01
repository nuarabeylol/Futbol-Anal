import datetime
import fcntl
import logging
import os
import sys
from contextlib import contextmanager
from zoneinfo import ZoneInfo

from api_client import FootballAPIClient
from config import SETTINGS
from excel_updater import create_backup, parse_event, update_workbook


def setup_logger(log_dir: str, tz_name: str) -> tuple[logging.Logger, str]:
    os.makedirs(log_dir, exist_ok=True)
    now = datetime.datetime.now(ZoneInfo(tz_name))
    log_file = os.path.join(log_dir, f"updater_{now.strftime('%Y%m%d')}.log")
    logger = logging.getLogger("football_updater")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)

    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger, log_file


@contextmanager
def acquire_lock(lock_path: str, logger: logging.Logger):
    os.makedirs(os.path.dirname(lock_path) or ".", exist_ok=True)
    fd = open(lock_path, "w")
    try:
        fcntl.flock(fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        logger.warning("Another updater instance is already running (%s). Exiting cleanly.", lock_path)
        fd.close()
        raise SystemExit(0)
    try:
        yield
    finally:
        fcntl.flock(fd.fileno(), fcntl.LOCK_UN)
        fd.close()


def maybe_upload_s3(settings, logger: logging.Logger) -> None:
    if not settings.s3_bucket:
        return
    try:
        import boto3
        s3 = boto3.client("s3")
        key = f"{settings.s3_prefix}/{os.path.basename(settings.excel_path)}"
        s3.upload_file(settings.excel_path, settings.s3_bucket, key)
        logger.info("Uploaded Excel to s3://%s/%s", settings.s3_bucket, key)
    except Exception as exc:
        logger.error("S3 upload failed: %s", exc)


def run(dry_run: bool = False) -> int:
    logger, log_file = setup_logger(SETTINGS.log_dir, SETTINGS.timezone)
    with acquire_lock(SETTINGS.lock_path, logger):
        tz = ZoneInfo(SETTINGS.timezone)
        today_str = datetime.datetime.now(tz).strftime("%Y-%m-%d")
        logger.info("Starting updater run (date=%s, dry_run=%s)", today_str, dry_run)

        try:
            create_backup(SETTINGS, logger)
            client = FootballAPIClient(SETTINGS, logger)

            scheduled = client.get_scheduled_events(today_str)
            live = client.get_live_events()

            by_id = {}
            for raw in scheduled + live:
                parsed = parse_event(raw, SETTINGS.timezone, SETTINGS.allowed_tournament_ids)
                if parsed:
                    by_id[parsed["event_id"]] = parsed

            events = list(by_id.values())
            logger.info("Parsed %d scoped events for %s", len(events), today_str)

            odds_by_event = {}
            if not dry_run:
                for ev in events[:50]:
                    odds_by_event[ev["event_id"]] = client.get_event_odds(ev["event_id"])

            summary = update_workbook(SETTINGS, events, odds_by_event, logger)
            logger.info("Update complete: %s | log=%s", summary, log_file)
            maybe_upload_s3(SETTINGS, logger)
            return 0
        except Exception as exc:
            logger.exception("Update failed (will retry on next 60-min run): %s", exc)
            return 1


if __name__ == "__main__":
    is_dry = "--dry-run" in sys.argv
    raise SystemExit(run(dry_run=is_dry))
