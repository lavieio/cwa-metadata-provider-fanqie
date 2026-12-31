# cwa-metadata-provider-fanqie

为 [Calibre-Web-Automated](https://github.com/crocodilestick/Calibre-Web-Automated) 提供的 **番茄小说** 元数据获取插件。

## 支持字段

- 书名 (`title`)
- 作者 (`authors`)
- 书籍链接 (`url`)
- 封面 (`cover`)
- 简介 (`description`，读取 `abstract`，不会误用详情页 `description` 中的作者个人签名)
- 出版社 (`publisher`：固定为 `番茄小说`)
- 日期 (`publishedDate`，按 UTC+8 转为 `YYYY-MM-DD`)
- 评分 (`rating`，将 10 分制评分换算为 1~5 整数星级)
- 语言 (`languages`：`["zh"]`)
- 标签 (`tags`：解析 `categoryV2` / `category` / `tags` 及完结/连载状态，自动去重)
- 标识符 (`identifiers`：`{"fanqie": "<book_id>"}`)

## 检索方式

1. **书号 / 链接直查（零配置开箱可用）**
   直接输入 15~22 位番茄 `book_id`（如 `7143038691944959011`）或书籍链接（`https://fanqienovel.com/page/<book_id>`），直接抓取详情页 SSR 数据。
2. **关键词搜索（需配置 Cookie）**
   番茄小说官方网页搜索接口 `fanqienovel.com/api/author/search/search_book/v1` 在无登录 Cookie 时返回空响应。请在后台配置从浏览器复制的 `fanqienovel.com` Cookie（需包含 `sessionid`）。未配置 Cookie 时关键词搜索会记录警告并返回空列表，不会报错。

## 获取番茄 Cookie 步骤

1. 在浏览器中打开并登录 [fanqienovel.com](https://fanqienovel.com)。
2. 按 `F12` 打开开发者工具，切换到 **Network（网络）** 面板，刷新页面或搜索一次。
3. 选中任意发往 `fanqienovel.com` 的请求，在 **Request Headers** 中复制完整的 `Cookie` 值（确保包含 `sessionid`）。
4. 粘贴到 CWA 的 **Settings > Metadata > 番茄小说（小扳手）> 番茄小说 Cookie** 中并保存，可点击 **Test connection** 验证是否有效。

## 安装方式

### 方式一：通过自定义仓库索引安装

将本仓库推送到 `https://github.com/lavieio/cwa-metadata-provider-fanqie` 后，可在 CWA 中使用本仓库生成的 `index.json`。

### 方式二：手动放入插件目录

将 [providers/fanqie/provider.py](providers/fanqie/provider.py) 复制到 CWA 的 `/config/metadata_providers/fanqie.py`，或在 Settings > Metadata 中启用社区插件。

## 配置项（Settings > Metadata 小扳手）

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `cookie` | `password` | `""` | 番茄小说网登录 Cookie（推荐，仅关键词搜索需要） |
| `limit` | `choice` | `"10"` | 每次搜索最大返回条数（`5` / `10` / `20`） |
| `fetch_details` | `bool` | `False` | 关键词搜索命中后是否额外拉取详情页补全简介与 `categoryV2` 标签 |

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
