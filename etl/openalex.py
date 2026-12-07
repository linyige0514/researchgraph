"""Thin OpenAlex HTTP client with bounded retries, backoff and Retry-After support."""
from __future__ import annotations

import logging
import os
import random
import time
from typing import Any, Iterator

import requests

log = logging.getLogger(__name__)

WORK_SELECT_FIELDS = [
    "id", "doi", "title", "publication_year", "publication_date", "type",
    "cited_by_count", "updated_date", "authorships", "referenced_works",
    "topics", "primary_location", "abstract_inverted_index",
]
# OpenAlex list responses return at most this many authorships per work
AUTHORSHIP_TRUNCATION_LIMIT = 100


class PermanentAPIError(RuntimeError):
    """A request that should not be retried (4xx other than 429)."""

    def __init__(self, message: str, status: int | None = None, body: str = ""):
        super().__init__(message)
        self.status = status
        self.body = body


class OpenAlexClient:
    def __init__(self, cfg: dict, session: requests.Session | None = None):
        oc = cfg["openalex"]
        self.base = oc["base_url"].rstrip("/")
        self.per_page = int(oc.get("per_page", 200))
        self.max_retries = int(oc.get("max_retries", 6))
        self.backoff = float(oc.get("backoff_base_seconds", 1.5))
        self.timeout = float(oc.get("timeout_seconds", 30))
        self.delay = float(oc.get("polite_delay_seconds", 0.1))
        self.api_key = os.getenv("OPENALEX_API_KEY") or None
        self.mailto = os.getenv("OPENALEX_MAILTO") or None
        self.session = session or requests.Session()
        self.request_count = 0
        self._select_supported = True
        self._id_filter_name = "ids.openalex"

    # -- low level -------------------------------------------------------
    def get(self, path: str, params: dict | None = None) -> dict:
        params = dict(params or {})
        if self.api_key:
            params["api_key"] = self.api_key
        if self.mailto:
            params["mailto"] = self.mailto
        url = f"{self.base}/{path.lstrip('/')}"
        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                time.sleep(self.delay)
                resp = self.session.get(url, params=params, timeout=self.timeout)
                self.request_count += 1
                if resp.status_code == 200:
                    return resp.json()
                if resp.status_code == 429 or resp.status_code >= 500:
                    wait = self._retry_after(resp) or self._backoff(attempt)
                    log.warning("OpenAlex %s on %s; retry %d in %.1fs",
                                resp.status_code, path, attempt + 1, wait)
                    time.sleep(wait)
                    last_err = RuntimeError(f"HTTP {resp.status_code}")
                    continue
                raise PermanentAPIError(f"HTTP {resp.status_code} for {resp.url}: {resp.text[:300]}",
                                        status=resp.status_code, body=resp.text[:2000])
            except (requests.ConnectionError, requests.Timeout) as e:
                wait = self._backoff(attempt)
                log.warning("Network error on %s (%s); retry %d in %.1fs", path, e, attempt + 1, wait)
                time.sleep(wait)
                last_err = e
        raise RuntimeError(f"OpenAlex request failed after {self.max_retries} retries: {last_err}")

    def _backoff(self, attempt: int) -> float:
        return self.backoff * (2 ** attempt) + random.uniform(0, 0.5)

    @staticmethod
    def _retry_after(resp: requests.Response) -> float | None:
        val = resp.headers.get("Retry-After")
        try:
            return float(val) if val else None
        except ValueError:
            return None

    # -- works -----------------------------------------------------------
    def _with_select(self, params: dict) -> dict:
        if self._select_supported:
            params = dict(params, select=",".join(WORK_SELECT_FIELDS))
        return params

    def get_works_page(self, params: dict) -> dict:
        """One page of /works; falls back to no `select` if the API rejects it."""
        try:
            return self.get("works", self._with_select(params))
        except PermanentAPIError as e:
            # Only fall back when the API's own error text is about `select` (not just the URL)
            if self._select_supported and e.status == 400 and "select" in e.body.lower():
                log.warning("`select` rejected; retrying without it")
                self._select_supported = False
                return self.get("works", params)
            raise

    def iter_works(self, filter_str: str, sort: str | None, cursor: str = "*",
                   max_results: int | None = None) -> Iterator[tuple[dict, str | None]]:
        """Yield (page_json, next_cursor) using cursor pagination."""
        fetched = 0
        while cursor:
            params = {"filter": filter_str, "per_page": self.per_page, "cursor": cursor}
            if sort:
                params["sort"] = sort
            page = self.get_works_page(params)
            results = page.get("results", [])
            next_cursor = page.get("meta", {}).get("next_cursor")
            fetched += len(results)
            yield page, next_cursor
            if not results or (max_results is not None and fetched >= max_results):
                break
            cursor = next_cursor

    def get_work(self, key: str) -> dict:
        return self.get(f"works/{key}")

    def get_works_by_ids(self, keys: list[str], minimal: bool = False) -> list[dict]:
        """Fetch up to 50 works per request by OpenAlex ID."""
        out: list[dict] = []
        for i in range(0, len(keys), 50):
            chunk = keys[i:i + 50]
            out.extend(self._works_by_id_chunk(chunk, minimal))
        return out

    def _works_by_id_chunk(self, chunk: list[str], minimal: bool) -> list[dict]:
        last: Exception | None = None
        for name in (self._id_filter_name, "openalex", "ids.openalex"):
            params: dict[str, Any] = {"filter": f"{name}:" + "|".join(chunk), "per_page": 50}
            try:
                if minimal:
                    params["select"] = ("id,doi,title,publication_year,publication_date,type,"
                                        "cited_by_count,updated_date")
                    res = self.get("works", params).get("results", [])
                else:
                    res = self.get_works_page(params).get("results", [])
                self._id_filter_name = name
                return res
            except PermanentAPIError as e:
                if e.status != 400:
                    raise
                last = e  # filter name not accepted; try the alternative spelling
        raise RuntimeError(f"OpenAlex rejected the ID filter: {last}")

    def list_topics(self, subfield_id: str) -> list[dict]:
        out, cursor = [], "*"
        while cursor:
            page = self.get("topics", {"filter": f"subfield.id:{subfield_id}",
                                       "per_page": 200, "cursor": cursor})
            res = page.get("results", [])
            out.extend(res)
            cursor = page.get("meta", {}).get("next_cursor") if res else None
        return out
