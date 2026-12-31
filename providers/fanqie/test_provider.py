from pathlib import Path

import requests
import requests_mock as rm

from provider import BOOK_URL_TEMPLATE, Fanqie

FIXTURES = Path(__file__).parent / "fixtures"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_identity_and_zero_config():
    assert Fanqie.__id__ == "fanqie"
    assert Fanqie().__name__ == "番茄小说"
    assert Fanqie.settings_fields == []


def test_direct_book_id_and_url(requests_mock):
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


def test_ongoing_rating_and_cover_fallback(requests_mock):
    detail_url = BOOK_URL_TEMPLATE.format(book_id="7200000000000000001")
    html_fallback = (
        '<script>window.__INITIAL_STATE__ = {"page":{'
        '"bookId":"7200000000000000001",'
        '"bookName":"我在精神病院学斩神",'
        '"author":"三九音域",'
        '"abstract":"测试简介",'
        '"category":"都市高武",'
        '"creationStatus":1,'
        '"lastPublishTime":"2024-03-15",'
        '"score":"8.9",'
        '"thumbUri":""'
        "}};</script>"
    )
    requests_mock.get(detail_url, text=html_fallback)
    records = Fanqie().search("7200000000000000001", generic_cover="fallback.svg")
    assert len(records) == 1
    rec = records[0]
    assert rec.cover == "fallback.svg"
    assert rec.rating == 4
    assert rec.publishedDate == "2024-03-15"
    assert rec.tags == ["都市高武", "连载"]

    html_proto_rel = html_fallback.replace('"thumbUri":""', '"thumbUri":"//p6-novel-sign.byteimg.com/cover.image"')
    requests_mock.get(detail_url, text=html_proto_rel)
    records = Fanqie().search("7200000000000000001", generic_cover="fallback.svg")
    assert records[0].cover == "https://p6-novel-sign.byteimg.com/cover.image"


def test_keyword_query_makes_no_request(requests_mock):
    requests_mock.register_uri(rm.ANY, rm.ANY, text="should not be called")
    assert Fanqie().search("十日终焉") == []
    assert requests_mock.called is False


def test_inactive_empty_and_network_errors(requests_mock):
    provider = Fanqie()
    provider.set_status(False)
    assert provider.search("7143038691944959011") == []
    provider.set_status(True)
    assert provider.search("   ") == []

    detail_url = BOOK_URL_TEMPLATE.format(book_id="7143038691944959011")
    requests_mock.get(detail_url, text=_read("empty.html"))
    assert provider.search("7143038691944959011") == []

    requests_mock.get(detail_url, status_code=404)
    assert provider.search("7143038691944959011") == []

    requests_mock.get(detail_url, exc=requests.ConnectionError("boom"))
    assert provider.search("7143038691944959011") == []


def test_test_connection(requests_mock):
    detail_url = BOOK_URL_TEMPLATE.format(book_id="7143038691944959011")
    requests_mock.get(detail_url, text=_read("book_detail.html"))
    ok, msg = Fanqie().test_connection()
    assert ok is True
    assert "十日终焉" in msg

    requests_mock.get(detail_url, exc=requests.Timeout("timeout"))
    ok, _ = Fanqie().test_connection()
    assert ok is False
