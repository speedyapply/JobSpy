"""LinkedIn controls for serial daily workers sharing the profile's run lock."""

import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from jobspy import SCRAPER_MAPPING, scrape_jobs
from jobspy.linkedin import LinkedIn
from jobspy.model import CompensationInterval, JobType, Site
from jobspy.util import RequestsRotating


def retry_seconds(value, now):
    if not value:
        return 0
    try:
        if value.strip().isdigit():
            return int(value)
        return max(0, parsedate_to_datetime(value).timestamp() - now)
    except (ValueError, TypeError, OverflowError, OSError):
        return 0


def controlled_search(settings, policy, directory):
    """Only the isolated worker changes its adapter registration."""
    report = {"requests": 0, "cache_hits": 0, "skipped_details": 0}
    run = directory.name
    path = directory.parent.parent / "linkedin.sqlite3"

    class PacedSession(RequestsRotating):
        def request(self, *args, **kwargs):
            if report.get("paused"):
                raise RuntimeError(report["paused"])
            delay = state.get("next_request", 0) - time.time()
            if delay > 0:
                time.sleep(delay)
            state["next_request"] = (
                time.time() + policy["minimum_request_interval_seconds"]
            )
            save_state()
            report["requests"] += 1
            # One attempt only. The shared request() retries 429s immediately.
            response = self._send(*args, **kwargs)
            if response.status_code == 429:
                now = time.time()
                state["streak"] = state.get("streak", 0) + 1
                state["until"] = now + max(
                    policy["fallback_cooldown_seconds"],
                    retry_seconds(response.headers.get("Retry-After"), now),
                )
                if state["streak"] >= policy["consecutive_429_limit"]:
                    state["suspended_run"] = run
                save_state()
                report["paused"] = pause_reason()
                raise RuntimeError(f"HTTP 429: {report['paused']}")
            return response

    def save_state():
        with db:
            db.execute(
                "INSERT OR REPLACE INTO control VALUES (1, ?)", (json.dumps(state),)
            )

    def pause_reason():
        if state.get("suspended_run") == run:
            return "LinkedIn suspended for remaining searches this run"
        if state.get("until", 0) > time.time():
            until = datetime.fromtimestamp(state["until"], timezone.utc)
            return f"LinkedIn cooldown until {until.isoformat()}"
        return None

    class DailyLinkedIn(LinkedIn):
        session_type = PacedSession

        def _fetch_details(self, job_id):
            key = (
                job_id,
                self.scraper_input.description_format.value,
                self.scraper_input.country_indeed.value,
            )
            row = db.execute(
                "SELECT details FROM cache WHERE id=? AND format=? AND country=? AND expires>?",
                (*key, time.time()),
            ).fetchone()
            if row:
                report["cache_hits"] += 1
                details = json.loads(row[0])
                if details["job_type"]:
                    details["job_type"] = [JobType(v) for v in details["job_type"]]
                if details["interval"]:
                    details["interval"] = CompensationInterval(details["interval"])
                return details
            if report.get("paused"):
                report["skipped_details"] += 1
                return {}
            details = super()._fetch_details(job_id)
            if details.get("description"):
                expires = time.time() + policy["description_cache_hours"] * 3600
                with db:
                    db.execute(
                        "INSERT OR REPLACE INTO cache VALUES (?, ?, ?, ?, ?)",
                        (*key, expires, json.dumps(details, default=lambda v: v.value)),
                    )
            return details

    # Main-thread setup and teardown bracket the single LinkedIn scraper thread.
    with closing(sqlite3.connect(path, check_same_thread=False)) as db:
        with db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS control (id INTEGER PRIMARY KEY, data TEXT)"
            )
            db.execute("""CREATE TABLE IF NOT EXISTS cache (
                id TEXT, format TEXT, country TEXT, expires REAL, details TEXT,
                PRIMARY KEY(id, format, country))""")
            db.execute("DELETE FROM cache WHERE expires<=?", (time.time(),))
        row = db.execute("SELECT data FROM control WHERE id=1").fetchone()
        state = json.loads(row[0]) if row else {}
        if reason := pause_reason():
            report["paused"] = reason
        previous = SCRAPER_MAPPING[Site.LINKEDIN]
        try:
            SCRAPER_MAPPING[Site.LINKEDIN] = DailyLinkedIn
            frame = scrape_jobs(**settings)
            # A successful search page alone doesn't mean detail limits lifted.
            if (
                report["requests"]
                and not report.get("paused")
                and not frame.attrs["errors"]
                and state.get("streak")
            ):
                state = {"next_request": state["next_request"]}
                save_state()
            return frame, report
        finally:
            SCRAPER_MAPPING[Site.LINKEDIN] = previous
