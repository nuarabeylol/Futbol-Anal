import logging
import time
from typing import Any, Dict, List, Optional
import requests

from config import Settings


class FootballAPIClient:
    def __init__(self, settings: Settings, logger: logging.Logger) -> None:
        self.settings = settings
        self.logger = logger
        self.session = requests.Session()
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://www.sofascore.com/",
        }
        if settings.api_key:
            headers[settings.api_key_header] = settings.api_key
        self.session.headers.update(headers)

    def _get_json(self, path: str, params: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        url = f"{self.settings.base_url}{path}"
        for attempt in range(1, self.settings.max_retries + 1):
            try:
                time.sleep(self.settings.request_delay_sec)
                resp = self.session.get(url, params=params, timeout=self.settings.request_timeout_sec)
                if resp.status_code == 429:
                    retry_after = float(resp.headers.get("Retry-After", self.settings.backoff_base_sec * (2 ** attempt)))
                    self.logger.warning("Rate limited (429) on %s; sleeping %.1fs (attempt %d/%d)", path, retry_after, attempt, self.settings.max_retries)
                    time.sleep(min(retry_after, 30.0))
                    continue
                if resp.status_code >= 500:
                    wait = self.settings.backoff_base_sec * (2 ** (attempt - 1))
                    self.logger.warning("Server error %d on %s; retry in %.1fs (%d/%d)", resp.status_code, path, wait, attempt, self.settings.max_retries)
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                return resp.json()
            except Exception as exc:
                wait = self.settings.backoff_base_sec * (2 ** (attempt - 1))
                self.logger.warning("Request failed for %s: %s (attempt %d/%d)", path, exc, attempt, self.settings.max_retries)
                if attempt < self.settings.max_retries:
                    time.sleep(wait)
        self.logger.error("Exhausted retries for %s", path)
        return None

    def get_scheduled_events(self, date_str: str) -> List[Dict[str, Any]]:
        data = self._get_json(f"/sport/football/scheduled-events/{date_str}")
        if not data:
            return []
        return data.get("events", [])

    def get_live_events(self) -> List[Dict[str, Any]]:
        data = self._get_json("/sport/football/events/live")
        if not data:
            return []
        return data.get("events", [])

    def get_event_odds(self, event_id: int) -> List[Dict[str, Any]]:
        data = self._get_json(f"/event/{event_id}/odds/1/all")
        if not data:
            return []
        return data.get("markets", [])
