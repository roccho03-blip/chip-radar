# 筹码雷达 V4.0（iPhone PWA）

这是一个可部署的 PWA + Python API 源码包。部署到支持 Python 的 HTTPS 主机后，可通过 iPhone Safari 添加到主屏幕，以独立窗口方式打开。**本压缩包不包含公网服务器或域名，也不代表应用已经上线。**

## V4.0 本版功能
- 沪深 A 股股票池过滤：排除北交所，并按名称过滤 ST/退市标记。
- 日线、周线分析；日线分析使用至少 250 条历史数据作为扫描门槛。
- 基于日线 OHLCV 的近似筹码分布、成本中枢、获利/套牢比例、量价趋势指标。
- 分批扫描、个股详情 API、事件式历史回测 API。
- **板块轮动快照**：新增 `GET /api/rotation`，使用板块涨跌幅、资金净流入和上涨家数构建截面观察分；网页端提供轮动热度列表及刷新按钮。
- PWA manifest、Service Worker 离线缓存、iOS 主屏幕图标。

## 板块轮动评分说明
当前权重为：板块涨跌幅百分位 45%、净流入百分位 35%、上涨家数占比百分位 20%。这是一种横截面观察排序，不代表真实逐笔资金流向，也不是筹码迁移数据。上游 AKShare 接口字段或可用性变化可能导致接口报错。

## 本地运行
需要 Python 3.10+。

```bash
python -m venv .venv
# macOS/Linux: source .venv/bin/activate
# Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn server:app --host 0.0.0.0 --port 8000
```

在项目目录运行以上命令后，浏览器访问 `http://127.0.0.1:8000`。本地 HTTP 仅用于测试；iPhone 正式添加主屏幕建议使用 HTTPS 域名。

## iPhone 安装
1. 在 iPhone Safari 打开部署后的 HTTPS 地址。
2. 点击底部“分享”图标。
3. 选择“添加到主屏幕”。
4. 确认名称“筹码雷达”，点击“添加”。
5. 从桌面图标启动。

## API
- `GET /api/health`：服务健康状态及版本号。
- `GET /api/universe`：沪深 A 股股票池。
- `GET /api/scan?limit=100&period=日线`：扫描指定数量股票。
- `GET /api/stock/600519?period=日线`：个股分析及历史数据。
- `GET /api/backtest/600519`：事件式历史回测。
- `GET /api/rotation?limit=15`：板块轮动观察列表。

## 重要限制
- 行情由 AKShare 公共接口按需获取；接口稳定性、限流、字段变化及授权受上游约束。本次仅完成源码静态检查，未在此环境验证 AKShare 实时接口连通性。
- 日线 OHLCV 无法还原逐笔成交，筹码曲线是估算，不是券商/交易所真实持仓分布。
- 当前扫描为逐股请求，建议先从 30–100 只开始；全市场扫描可能耗时较长，并受数据源限流影响。
- 回测未完整纳入手续费、滑点、涨跌停不可成交、停复牌、公司行动、历史 ST 状态及幸存者偏差，不可据此推断实盘收益。
- 板块轮动分数是研究观察指标，不构成投资建议。

## 部署说明
将整个目录部署到支持 Python 3.10+ 的服务，安装 `requirements.txt`，启动命令为 `uvicorn server:app --host 0.0.0.0 --port $PORT`（若平台使用固定端口则按平台配置调整）。务必启用 HTTPS。公开部署前建议增加访问频率限制、错误日志和行情缓存。
