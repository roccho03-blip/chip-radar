# 筹码雷达 3.2（网页部署版）

## Render 部署
1. 将本目录所有文件上传到 GitHub 私有仓库根目录（不是只上传 ZIP）。
2. Render Dashboard → New → Blueprint，连接 GitHub 仓库。
3. Render 读取 `render.yaml` 后创建服务，点击 Apply。
4. 等待部署完成，打开 Render 分配的 `https://....onrender.com` 地址。

## 本地运行
`pip install -r requirements.txt`
`uvicorn main:app --host 0.0.0.0 --port 8000`

## 说明
- 沪深 A 股日线分析示例，支持单只股票代码查询。
- 行情来自 AKShare 公共数据接口，可能受接口变化、网络及限流影响。
- 筹码峰为基于历史收盘价和成交量的近似估算，不是交易所或券商真实持仓分布。
- 本工具仅供研究，不构成投资建议；当前版本不提供全市场扫描和完整历史回测。
