# cwa-metadata-provider-fanqie

为 [Calibre-Web-Automated](https://github.com/crocodilestick/Calibre-Web-Automated) 提供的 **番茄小说** 元数据获取插件（零配置直查版）。

## 支持字段

- 书名 (`title`)
- 作者 (`authors`)
- 书籍链接 (`url`)
- 封面 (`cover`)
- 简介 (`description`，读取 `abstract`，不会误用详情页 `description` 中的作者个人签名)
- 出版社 (`publisher`：固定为 `番茄小说`)
- 日期 (`publishedDate`，按 UTC+8 转为 `YYYY-MM-DD`)
- 评分 (`rating`，若有 10 分制评分则换算为 1~5 整数星级)
- 语言 (`languages`：`["zh"]`)
- 标签 (`tags`：解析 `categoryV2` / `category` / `tags` 及完结/连载状态，自动去重)
- 标识符 (`identifiers`：`{"fanqie": "<book_id>"}`)

## 使用方式（零配置）

在 CWA 编辑书籍元数据时，在搜索框输入以下任意一种即可直查详情页元数据：

- 15~22 位番茄 `book_id`，例如：`7143038691944959011`
- 番茄书籍链接，例如：`https://fanqienovel.com/page/7143038691944959011`

> **为什么暂不支持按书名关键词搜索？**
> 番茄小说官方网页搜索接口（`/api/author/search/search_book/v1`）强制校验前端 JS 动态生成的 `a_bogus` 反爬签名；仅靠纯 HTTP 请求（即使携带有效登录 Cookie）也会返回空响应。本插件专注于零配置、稳定可用的官方详情页直查；输入纯书名关键词时会直接返回空列表且不发起无效请求。

## 安装方式

### 方式一：通过自定义仓库索引安装

将本仓库推送到 `https://github.com/lavieio/cwa-metadata-provider-fanqie` 后，可在 CWA 中使用本仓库生成的 `index.json`。

### 方式二：手动放入插件目录

将 [providers/fanqie/provider.py](providers/fanqie/provider.py) 复制到 CWA 的 `/config/metadata_providers/fanqie.py`，然后刷新或重启 CWA 容器使其加载。

## 本地校验与测试

```bash
python scripts/run_tests.py
```

Linux / CI 环境也可使用官方流程：

```bash
scripts/make_stub.sh /tmp/stub
PYTHONPATH=/tmp/stub python scripts/build_index.py --check
PYTHONPATH=/tmp/stub:providers/fanqie python -m pytest -q providers/fanqie
```

## 许可

GPL-3.0-or-later，与 Calibre-Web-Automated 保持一致。
