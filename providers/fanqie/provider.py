# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fanqie Novel (番茄小说) metadata provider for Calibre-Web-Automated.

Zero-config direct lookup via book_id or fanqienovel.com/page/<book_id> URL.
"""

from datetime import datetime, timedelta, timezone
import json
import re
from typing import Dict, List, Optional, Tuple

import requests

from cps import logger
from cps.services.Metadata import MetaRecord, MetaSourceInfo, Metadata

log = logger.create()

BOOK_URL_TEMPLATE = "https://fanqienovel.com/page/{book_id}"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Referer": "https://fanqienovel.com/",
}

REQUEST_TIMEOUT = (5, 20)
DIRECT_ID_RE = re.compile(r"^\s*(\d{15,22})\s*$")
BOOK_URL_RE = re.compile(r"fanqienovel\.com/page/(\d+)")
STATE_PREFIX_RE = re.compile(r"window\.__INITIAL_STATE__\s*=\s*")
DATE_RE = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})")
CATEGORY_SPLIT_RE = re.compile(r"[·,，、/]+")
TZ_CN = timezone(timedelta(hours=8))


class Fanqie(Metadata):
    __name__ = "番茄小说"
    __id__ = "fanqie"
    settings_fields: List[dict] = []

    def _source(self) -> MetaSourceInfo:
        return MetaSourceInfo(
            id=self.__id__,
            description=self.__name__,
            link="https://fanqienovel.com",
        )

    @staticmethod
    def _extract_book_id(query: str) -> Optional[str]:
        if m := DIRECT_ID_RE.match(query):
            return m.group(1)
        if m := BOOK_URL_RE.search(query):
            return m.group(1)
        return None

    @staticmethod
    def _extract_initial_state(page_html: str) -> Optional[Dict]:
        m = STATE_PREFIX_RE.search(page_html)
        if not m:
            return None
        brace_idx = page_html.find("{", m.end())
        if brace_idx == -1:
            return None
        try:
            data, _ = json.JSONDecoder().raw_decode(page_html, brace_idx)
        except (TypeError, ValueError) as exc:
            log.warning("Failed to decode Fanqie __INITIAL_STATE__: %s", exc)
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def _normalize_date(raw) -> Optional[str]:
        if raw in (None, ""):
            return None
        if isinstance(raw, (int, float)):
            ts = float(raw)
            if ts > 1e11:
                ts /= 1000.0
            if ts <= 0:
                return None
            try:
                return datetime.fromtimestamp(ts, tz=TZ_CN).strftime("%Y-%m-%d")
            except (OverflowError, OSError, ValueError):
                return None
        text = str(raw).strip()
        if not text:
            return None
        if text.isdigit():
            return Fanqie._normalize_date(int(text))
        if m := DATE_RE.search(text):
            year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if 1900 <= year <= 2100 and 1 <= month <= 12 and 1 <= day <= 31:
                return f"{year:04d}-{month:02d}-{day:02d}"
        return None

    @staticmethod
    def _parse_rating(raw) -> int:
        if raw in (None, ""):
            return 0
        try:
            score = float(raw)
        except (TypeError, ValueError):
            return 0
        if score <= 0:
            return 0
        return max(0, min(5, int(round(score / 2.0))))

    @staticmethod
    def _parse_tags(info: Dict) -> List[str]:
        raw_tags: List[str] = []

        cat_v2 = info.get("categoryV2") or info.get("category_v2")
        if isinstance(cat_v2, str) and cat_v2.strip():
            try:
                parsed = json.loads(cat_v2)
            except (TypeError, ValueError):
                parsed = []
            if isinstance(parsed, list):
                for item in parsed:
                    if isinstance(item, dict) and item.get("Name"):
                        raw_tags.append(str(item["Name"]))
        elif isinstance(cat_v2, list):
            for item in cat_v2:
                if isinstance(item, dict) and item.get("Name"):
                    raw_tags.append(str(item["Name"]))

        category = info.get("category")
        if isinstance(category, str) and category.strip():
            raw_tags.extend(part.strip() for part in CATEGORY_SPLIT_RE.split(category) if part.strip())

        tags_field = info.get("tags")
        if isinstance(tags_field, list):
            for item in tags_field:
                if isinstance(item, str) and item.strip():
                    raw_tags.append(item.strip())
                elif isinstance(item, dict) and item.get("Name"):
                    raw_tags.append(str(item["Name"]))
        elif isinstance(tags_field, str) and tags_field.strip():
            raw_tags.extend(part.strip() for part in CATEGORY_SPLIT_RE.split(tags_field) if part.strip())

        creation_status = info.get("creationStatus")
        if creation_status is None:
            creation_status = info.get("creation_status")
        if creation_status is not None and str(creation_status).strip() != "":
            status_str = str(creation_status).strip()
            if status_str == "0":
                raw_tags.append("完结")
            elif status_str == "1":
                raw_tags.append("连载")

        seen = set()
        result: List[str] = []
        for tag in raw_tags:
            cleaned = str(tag).strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                result.append(cleaned)
        return result

    @staticmethod
    def _normalize_cover(raw: Optional[str], generic_cover: str) -> str:
        if not raw:
            return generic_cover
        url = str(raw).strip()
        if not url:
            return generic_cover
        if url.startswith("//"):
            return f"https:{url}"
        return url

    def _map_record(self, info: Dict, generic_cover: str) -> Optional[MetaRecord]:
        book_id = str(info.get("bookId") or info.get("book_id") or "").strip()
        title = str(info.get("bookName") or info.get("book_name") or "").strip()
        if not book_id or not title:
            return None

        author = str(info.get("author") or info.get("authorName") or info.get("author_name") or "").strip()
        authors = [author] if author else []

        # NOTE: On Fanqie detail pages, `page["description"]` is the author's personal bio.
        # Always use `abstract` for the book synopsis.
        description = str(info.get("abstract") or "").strip()

        published_date = (
            self._normalize_date(info.get("lastPublishTime"))
            or self._normalize_date(info.get("last_publish_time"))
            or self._normalize_date(info.get("create_time"))
        )

        cover = self._normalize_cover(
            info.get("thumbUri") or info.get("thumb_url"),
            generic_cover,
        )

        return MetaRecord(
            id=book_id,
            title=title,
            authors=authors,
            url=BOOK_URL_TEMPLATE.format(book_id=book_id),
            source=self._source(),
            cover=cover,
            description=description,
            publisher="番茄小说",
            publishedDate=published_date,
            rating=self._parse_rating(info.get("score")),
            languages=["zh"],
            tags=self._parse_tags(info),
            identifiers={"fanqie": book_id},
        )

    def _fetch_detail_record(self, book_id: str, generic_cover: str) -> Optional[MetaRecord]:
        url = BOOK_URL_TEMPLATE.format(book_id=book_id)
        try:
            response = requests.get(url, headers=DEFAULT_HEADERS, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
        except Exception as exc:
            log.warning("Fanqie detail request failed for %s: %s", book_id, exc)
            return None

        state = self._extract_initial_state(response.text)
        if not state:
            log.warning("Fanqie detail page missing __INITIAL_STATE__ for %s", book_id)
            return None

        page = state.get("page")
        if not isinstance(page, dict) or (not page.get("bookId") and not page.get("bookName")):
            return None

        return self._map_record(page, generic_cover)

    def search(
        self,
        query: str,
        generic_cover: str = "",
        locale: str = "en",
    ) -> List[MetaRecord]:
        if not self.active or not query or not query.strip():
            return []

        book_id = self._extract_book_id(query.strip())
        if not book_id:
            log.debug(
                "Fanqie only supports direct lookup via book_id or fanqienovel.com/page/<id> URL"
            )
            return []

        detail = self._fetch_detail_record(book_id, generic_cover)
        return [detail] if detail else []

    def test_connection(self) -> Tuple[bool, str]:
        probe = self._fetch_detail_record("7143038691944959011", "")
        if not probe:
            return False, "番茄详情页直查失败，请检查网络连接。"
        return True, f"详情页直查可用（测试获取《{probe.title}》成功）。"
