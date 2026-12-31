# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fanqie Novel (番茄小说) metadata provider for Calibre-Web-Automated."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import re
from typing import Dict, List, Optional, Tuple

import requests

from cps import logger
from cps.services.Metadata import MetaRecord, MetaSourceInfo, Metadata

log = logger.create()

SEARCH_URL = "https://fanqienovel.com/api/author/search/search_book/v1"
BOOK_URL_TEMPLATE = "https://fanqienovel.com/page/{book_id}"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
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
    settings_help = (
        "直接输入番茄 book_id 或书籍链接（fanqienovel.com/page/...）无需配置即可直查详情页；"
        "按书名关键词搜索需要在下方填写番茄小说网登录 Cookie（包含 sessionid）。"
    )
    settings_link = "https://fanqienovel.com"
    settings_fields = [
        {
            "key": "cookie",
            "label": "番茄小说 Cookie",
            "type": "password",
            "recommended": True,
            "default": "",
            "help": "浏览器登录 fanqienovel.com 后在开发者工具中复制请求 Cookie（需包含 sessionid），用于关键词搜索。",
        },
        {
            "key": "limit",
            "label": "每次搜索返回条数",
            "type": "choice",
            "choices": [["5", "5"], ["10", "10"], ["20", "20"]],
            "default": "10",
        },
        {
            "key": "fetch_details",
            "label": "拉取详情页补充简介与标签",
            "type": "bool",
            "default": False,
            "help": "关键词搜索命中后额外拉取官方详情页，补全完整简介与 categoryV2 分类标签。",
        },
    ]

    def _source(self) -> MetaSourceInfo:
        return MetaSourceInfo(
            id=self.__id__,
            description=self.__name__,
            link="https://fanqienovel.com",
        )

    def _get_cookie(self) -> str:
        raw = self.setting("cookie")
        return str(raw).strip() if raw else ""

    def _get_limit(self) -> int:
        raw = self.setting("limit")
        try:
            value = int(raw)
        except (TypeError, ValueError):
            value = 10
        return max(1, min(20, value))

    def _get_fetch_details(self) -> bool:
        raw = self.setting("fetch_details")
        if isinstance(raw, str):
            return raw.strip().lower() in {"1", "true", "yes", "on"}
        return bool(raw)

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
            response = requests.get(
                url,
                headers={
                    **DEFAULT_HEADERS,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                },
                timeout=REQUEST_TIMEOUT,
            )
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

    @staticmethod
    def _extract_search_items(payload) -> List[Dict]:
        if not isinstance(payload, dict):
            return []
        data = payload.get("data")
        if isinstance(data, dict):
            items = data.get("search_book_data_list")
            if isinstance(items, list):
                return [item for item in items if isinstance(item, dict)]
            fallback = data.get("book_data")
            if isinstance(fallback, list):
                return [item for item in fallback if isinstance(item, dict)]
        elif isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        return []

    def _search_by_keyword(self, query: str, cookie: str, limit: int) -> List[Dict]:
        headers = {
            **DEFAULT_HEADERS,
            "Accept": "application/json, text/plain, */*",
            "Cookie": cookie,
        }
        try:
            response = requests.get(
                SEARCH_URL,
                params={
                    "filter": "127,127,127,127",
                    "page_count": limit,
                    "page_index": 0,
                    "query_type": 0,
                    "query_word": query,
                },
                headers=headers,
                timeout=REQUEST_TIMEOUT,
            )
            response.raise_for_status()
        except Exception as exc:
            log.warning("Fanqie search request failed: %s", exc)
            return []

        if not response.text or not response.text.strip():
            log.warning(
                "Fanqie search returned empty response; Cookie may be missing or expired"
            )
            return []

        try:
            payload = response.json()
        except ValueError as exc:
            log.warning("Fanqie search returned invalid JSON: %s", exc)
            return []

        return self._extract_search_items(payload)[:limit]

    def search(
        self,
        query: str,
        generic_cover: str = "",
        locale: str = "en",
    ) -> List[MetaRecord]:
        if not self.active or not query or not query.strip():
            return []

        cleaned_query = query.strip()
        if book_id := self._extract_book_id(cleaned_query):
            detail = self._fetch_detail_record(book_id, generic_cover)
            return [detail] if detail else []

        cookie = self._get_cookie()
        if not cookie:
            log.warning(
                "Fanqie keyword search requires Cookie in provider settings; "
                "use a book_id or fanqienovel.com/page/<id> URL for zero-config lookup"
            )
            return []

        limit = self._get_limit()
        items = self._search_by_keyword(cleaned_query, cookie, limit)
        if not items:
            return []

        records: List[MetaRecord] = []
        for item in items:
            record = self._map_record(item, generic_cover)
            if record:
                records.append(record)

        if not records or not self._get_fetch_details():
            return records

        enriched: List[MetaRecord] = list(records)
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="fanqie") as executor:
            futures = {
                executor.submit(self._fetch_detail_record, rec.id, generic_cover): idx
                for idx, rec in enumerate(records)
            }
            for future, idx in futures.items():
                try:
                    detail = future.result()
                except Exception as exc:
                    log.warning("Fanqie detail enrichment error for %s: %s", records[idx].id, exc)
                    continue
                if detail:
                    if not detail.rating and records[idx].rating:
                        detail.rating = records[idx].rating
                    enriched[idx] = detail

        return enriched

    def test_connection(self) -> Tuple[bool, str]:
        cookie = self._get_cookie()
        if cookie:
            headers = {
                **DEFAULT_HEADERS,
                "Accept": "application/json, text/plain, */*",
                "Cookie": cookie,
            }
            try:
                response = requests.get(
                    SEARCH_URL,
                    params={
                        "filter": "127,127,127,127",
                        "page_count": 1,
                        "page_index": 0,
                        "query_type": 0,
                        "query_word": "十日终焉",
                    },
                    headers=headers,
                    timeout=REQUEST_TIMEOUT,
                )
                response.raise_for_status()
            except Exception as exc:
                return False, f"请求番茄搜索接口失败：{exc}"

            if not response.text or not response.text.strip():
                return False, "番茄搜索返回空响应，请检查 Cookie（尤其是 sessionid）是否有效或已过期。"
            try:
                payload = response.json()
            except ValueError:
                return False, "番茄搜索未返回合法 JSON，请检查 Cookie（尤其是 sessionid）是否有效或已过期。"

            items = self._extract_search_items(payload)
            if not items:
                return False, "番茄搜索未返回结果，请检查 Cookie（尤其是 sessionid）是否有效或已过期。"
            return True, f"Cookie 有效，关键词搜索连接正常（返回 {len(items)} 条测试结果）。"

        probe = self._fetch_detail_record("7143038691944959011", "")
        if not probe:
            return False, "未配置 Cookie，且番茄详情页直查探活失败，请检查网络连接。"
        return True, "详情页直查可用（支持直接输入 book_id 或书籍链接）；如需按书名搜索，请配置番茄小说 Cookie。"
