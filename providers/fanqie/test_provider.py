import json
from pathlib import Path

import requests

from cps.services import provider_settings
from provider import BOOK_URL_TEMPLATE, Fanqie, SEARCH_URL

FIXTURES = Path(__file__).parent / "fixtures"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_identity_and_settings_schema():
    assert Fanqie.__id__ == "fanqie"
    assert Fanqie().__name__ == "番茄小说"
    keys = [field["key"] for field in Fanqie.settings_fields]
    assert keys == ["cookie", "limit", "fetch_details"]


def test_direct_book_id_and_url_without_cookie(requests_mock):
    detail_url = BOOK_URL_TEMPLATE.format(book_id="7143038691944959011")
    requests_mock.get(detail_url, text=_read("book_detail.html"))

    for query in (
        "7143038691944959011",
        "https://fanqienovel.com/page/7143038691944959011",
    ):
        records = Fanqie().search(query)
        assert len(records) == 1
        rec = records[0]
        assert rec.id == "7143038691944959011"
        assert rec.title == "十日终焉"
        assert rec.authors == ["杀虫队队员"]
        assert rec.url == detail_url
        assert rec.source.id == "fanqie"
        assert rec.publisher == "番茄小说"
        assert rec.languages == ["zh"]
        # Must use abstract (including semicolon inside string), NOT author bio in page.description.
        assert rec.description == "当我以为这只是寻常的一天时，却发现自己被捉到了终焉之地。;这里没有退路。"
        assert "心中有个世界" not in rec.description
        assert rec.tags == ["悬疑脑洞", "无限流", "完结"]
        # 1761919823 -> 2025-10-31T22:10:23+08:00
        assert rec.publishedDate == "2025-10-31"
        assert rec.identifiers == {"fanqie": "7143038691944959011"}


def test_keyword_search_without_cookie_returns_empty(requests_mock):
    adapter = requests_mock.get(SEARCH_URL, text=_read("search.json"))
    assert Fanqie().search("十日终焉") == []
    assert adapter.called is False


def test_keyword_search_with_cookie(requests_mock):
    requests_mock.get(SEARCH_URL, json=json.loads(_read("search.json")))
    provider_settings.set_values("fanqie", {"cookie": "sessionid=abc123", "limit": "5"})
    try:
        records = Fanqie().search("十日终焉", generic_cover="fallback.svg")
        assert len(records) == 2
        assert requests_mock.last_request.headers["Cookie"] == "sessionid=abc123"
        assert requests_mock.last_request.qs["page_count"] == ["5"]

        first = records[0]
        assert first.id == "7143038691944959011"
        assert first.cover == "https://p6-novel-sign.byteimg.com/novel-pic/thumb.image"
        assert first.rating == 5
        assert first.tags == ["悬疑", "无限流", "完结"]

        second = records[1]
        assert second.cover == "fallback.svg"
        assert second.rating == 4
        assert second.publishedDate == "2024-03-15"
        assert second.tags == ["都市高武", "连载"]
    finally:
        provider_settings.set_values("fanqie", {})


def test_fetch_details_enrichment_preserves_rating(requests_mock):
    requests_mock.get(SEARCH_URL, json=json.loads(_read("search.json")))
    requests_mock.get(
        BOOK_URL_TEMPLATE.format(book_id="7143038691944959011"),
        text=_read("book_detail.html"),
    )
    requests_mock.get(
        BOOK_URL_TEMPLATE.format(book_id="7200000000000000001"),
        status_code=404,
    )
    provider_settings.set_values("fanqie", {"cookie": "sessionid=abc123", "fetch_details": True})
    try:
        records = Fanqie().search("十日终焉")
        assert len(records) == 2
        assert "悬疑脑洞" in records[0].tags
        assert records[0].description.startswith("当我以为这只是寻常的一天时")
        assert records[0].rating == 5
        assert records[1].id == "7200000000000000001"
        assert records[1].tags == ["都市高武", "连载"]
    finally:
        provider_settings.set_values("fanqie", {})


def test_inactive_empty_invalid_and_network_errors(requests_mock):
    provider = Fanqie()
    provider.set_status(False)
    assert provider.search("7143038691944959011") == []
    provider.set_status(True)
    assert provider.search("   ") == []

    requests_mock.get(
        BOOK_URL_TEMPLATE.format(book_id="7143038691944959011"),
        text=_read("empty.html"),
    )
    assert provider.search("7143038691944959011") == []

    provider_settings.set_values("fanqie", {"cookie": "expired=1"})
    try:
        requests_mock.get(SEARCH_URL, text="")
        assert provider.search("十日终焉") == []

        requests_mock.get(SEARCH_URL, text="not-json")
        assert provider.search("十日终焉") == []

        requests_mock.get(SEARCH_URL, exc=requests.ConnectionError("boom"))
        assert provider.search("十日终焉") == []
    finally:
        provider_settings.set_values("fanqie", {})


def test_test_connection(requests_mock):
    # Without cookie: probes detail page.
    detail_url = BOOK_URL_TEMPLATE.format(book_id="7143038691944959011")
    requests_mock.get(detail_url, text=_read("book_detail.html"))
    ok, msg = Fanqie().test_connection()
    assert ok is True
    assert "Cookie" in msg

    requests_mock.get(detail_url, exc=requests.Timeout("timeout"))
    ok, _ = Fanqie().test_connection()
    assert ok is False

    # With cookie: probes search API.
    provider_settings.set_values("fanqie", {"cookie": "sessionid=abc"})
    try:
        requests_mock.get(SEARCH_URL, json=json.loads(_read("search.json")))
        ok, _ = Fanqie().test_connection()
        assert ok is True

        requests_mock.get(SEARCH_URL, text="")
        ok, msg = Fanqie().test_connection()
        assert ok is False
        assert "sessionid" in msg
    finally:
        provider_settings.set_values("fanqie", {})
