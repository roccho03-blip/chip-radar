"""筹码雷达分析引擎。筹码为基于日线 OHLCV 的近似估算，不代表真实账户持仓。"""
from __future__ import annotations
import numpy as np
import pandas as pd


def fetch_universe() -> pd.DataFrame:
    import akshare as ak
    raw = ak.stock_zh_a_spot_em()
    df = raw.rename(columns={"代码": "code", "名称": "name", "所属行业": "industry"})
    if "industry" not in df:
        df["industry"] = "未知"
    df["code"] = df["code"].astype(str).str.zfill(6)
    # 沪深主板、创业板、科创板；明确排除北交所及风险警示证券
    df = df[df.code.str.startswith(("60", "68", "00", "30"))]
    df = df[~df.name.astype(str).str.contains(r"ST|退", case=False, na=False)]
    return df[["code", "name", "industry"]].drop_duplicates().reset_index(drop=True)


def fetch_history(code: str, start_date, end_date) -> pd.DataFrame:
    import akshare as ak
    raw = ak.stock_zh_a_hist_em(symbol=str(code), period="daily",
        start_date=pd.Timestamp(start_date).strftime("%Y%m%d"),
        end_date=pd.Timestamp(end_date).strftime("%Y%m%d"), adjust="")
    if raw.empty:
        return pd.DataFrame()
    df = raw.rename(columns={"日期":"date", "开盘":"open", "最高":"high", "最低":"low",
        "收盘":"close", "成交量":"volume", "成交额":"amount", "换手率":"turnover"})
    df["date"] = pd.to_datetime(df.date)
    for col in ["open", "high", "low", "close", "volume", "amount", "turnover"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df[["date", "open", "high", "low", "close", "volume", "amount", "turnover"]].dropna().sort_values("date").reset_index(drop=True)


def make_weekly(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty: return df.copy()
    x = df.set_index("date").sort_index()
    out = x.resample("W-FRI").agg({"open":"first", "high":"max", "low":"min", "close":"last",
        "volume":"sum", "amount":"sum", "turnover":"sum"}).dropna()
    return out[out.volume > 0].reset_index()


def chip_profile(df: pd.DataFrame, bins: int = 80) -> dict | None:
    """用典型价三角分布+换手衰减估算筹码；不具备逐笔成交精度。"""
    x = df.tail(250).copy()
    if len(x) < 30: return None
    lo, hi = float(x.low.min()), float(x.high.max())
    if not np.isfinite(lo + hi) or hi <= lo: return None
    edges = np.linspace(lo, hi, bins + 1)
    centers = (edges[:-1] + edges[1:]) / 2
    chip = np.zeros(bins, dtype=float)
    for r in x.itertuples(index=False):
        typical = (float(r.high) + float(r.low) + 2 * float(r.close)) / 4
        width = max((float(r.high) - float(r.low)) / 2, (hi - lo) / bins)
        weights = np.maximum(0, 1 - np.abs(centers - typical) / width)
        if weights.sum() <= 0: weights[np.argmin(np.abs(centers - typical))] = 1
        weights /= weights.sum()
        turnover = float(r.turnover) if np.isfinite(r.turnover) else 1.0
        decay = np.clip(turnover / 100.0, 0, 0.35)
        chip *= (1 - decay)
        chip += weights * max(float(r.volume), 0)
    if chip.sum() <= 0: return None
    p = chip / chip.sum(); cdf = np.cumsum(p)
    q = {f"p{int(v*100)}": float(centers[min(np.searchsorted(cdf, v), bins-1)]) for v in (.1,.35,.5,.65,.9)}
    avg = float(np.sum(centers * p)); close = float(x.close.iloc[-1])
    width70 = (q["p65"] - q["p35"]) / avg * 100 if avg else np.nan
    width80 = (q["p90"] - q["p10"]) / avg * 100 if avg else np.nan
    profit = float(p[centers < close].sum() * 100)
    return {"avg_cost":avg, "width70":width70, "width80":width80,
        "profit_ratio":profit, "loss_ratio":100-profit,
        "centers":centers.tolist(), "distribution":p.tolist(), **q}


def analyze_stock(code: str, name: str, df: pd.DataFrame, industry: str = "未知") -> dict:
    x = df.copy().sort_values("date").reset_index(drop=True)
    if len(x) < 60: return {"code":code,"name":name,"industry":industry,"score":0,"state":"数据不足"}
    last = x.iloc[-1]
    vol5, vol20 = x.volume.rolling(5).mean().iloc[-1], x.volume.rolling(20).mean().iloc[-1]
    vol_ratio = float(vol5 / vol20) if pd.notna(vol20) and vol20 > 0 else np.nan
    r5 = (float(last.close) / float(x.close.iloc[-6]) - 1) * 100
    r20 = (float(last.close) / float(x.close.iloc[-21]) - 1) * 100
    ma20, ma60 = float(x.close.rolling(20).mean().iloc[-1]), float(x.close.rolling(60).mean().iloc[-1])
    prev20high = float(x.high.iloc[-21:-1].max())
    chip = chip_profile(x)
    if chip is None: return {"code":code,"name":name,"industry":industry,"score":0,"state":"数据不足"}
    # 分项评分仅用于排序；权重和阈值须由回测校准
    concentration = float(np.clip(100 - chip["width70"] * 5, 0, 100))
    volume_score = float(np.clip(50 + (vol_ratio - 1) * 25, 0, 100)) if np.isfinite(vol_ratio) else 50
    price_vs_cost = float(last.close / chip["avg_cost"] - 1)
    cost_position = float(np.clip(50 + price_vs_cost * 180, 0, 100))
    cost_prev = chip_profile(x.iloc[:-5]) if len(x) > 65 else None
    migration_pct = ((chip["avg_cost"] / cost_prev["avg_cost"] - 1) * 100) if cost_prev and cost_prev["avg_cost"] else 0
    migration_score = float(np.clip(50 + migration_pct * 8, 0, 100))
    trend_score = float(np.clip(50 + r20 * 2, 0, 100))
    score = round(.25*concentration + .20*volume_score + .20*cost_position + .20*migration_score + .15*trend_score, 1)
    narrowing = bool(cost_prev and chip["width70"] < cost_prev["width70"] * .92)
    breakout = bool(float(last.close) > prev20high and np.isfinite(vol_ratio) and vol_ratio > 1.3)
    high_distribution = bool(price_vs_cost > .12 and np.isfinite(vol_ratio) and vol_ratio > 1.5 and chip["width80"] > 15 and r5 < 8)
    if high_distribution: state = "高位松动"
    elif breakout and migration_pct > .3: state = "主升迁移"
    elif narrowing and abs(r20) < 12: state = "底部集中"
    else: state = "观察"
    return {"code":str(code),"name":str(name),"industry":str(industry or "未知"),"score":score,"state":state,
        "close":round(float(last.close),2),"change_5d_pct":round(r5,2),"change_20d_pct":round(r20,2),
        "vol_ratio_5_20":round(vol_ratio,2) if np.isfinite(vol_ratio) else None,
        "chip_avg_cost_est":round(chip["avg_cost"],2),"chip_width_70_pct":round(chip["width70"],2),
        "chip_width_80_pct":round(chip["width80"],2),"profit_ratio_est_pct":round(chip["profit_ratio"],1),
        "loss_ratio_est_pct":round(chip["loss_ratio"],1),"migration_5d_pct":round(migration_pct,2),
        "breakout_20d":breakout,"above_ma20":bool(last.close > ma20),"above_ma60":bool(last.close > ma60),
        "last_date":pd.Timestamp(last.date).strftime("%Y-%m-%d"),
        "chip_curve":{"price":chip["centers"],"share":chip["distribution"]}}


def backtest_signals(df: pd.DataFrame) -> dict:
    """事件式粗回测：信号日收盘后观察未来收益，不含交易成本/滑点。"""
    rows=[]
    for i in range(260, len(df)-20):
        hist=df.iloc[:i+1]
        a=analyze_stock("TEST","测试",hist)
        if a["state"] in ("底部集中","主升迁移"):
            close=float(df.close.iloc[i])
            rows.append({"date":pd.Timestamp(df.date.iloc[i]).strftime("%Y-%m-%d"),
                "signal":a["state"],"return_5d_pct":(float(df.close.iloc[i+5])/close-1)*100,
                "return_10d_pct":(float(df.close.iloc[i+10])/close-1)*100,
                "return_20d_pct":(float(df.close.iloc[i+20])/close-1)*100})
    if not rows: return {"sample_count":0,"message":"历史区间内没有触发信号，或数据不足。"}
    out=pd.DataFrame(rows)
    return {"sample_count":len(out),"avg_5d_pct":round(out.return_5d_pct.mean(),2),
        "avg_10d_pct":round(out.return_10d_pct.mean(),2),"avg_20d_pct":round(out.return_20d_pct.mean(),2),
        "win_rate_5d_pct":round((out.return_5d_pct>0).mean()*100,1),
        "win_rate_10d_pct":round((out.return_10d_pct>0).mean()*100,1),
        "win_rate_20d_pct":round((out.return_20d_pct>0).mean()*100,1),"events":out.tail(100).round(2).to_dict("records")}


def fetch_sector_rotation() -> list[dict]:
    """读取同花顺行业板块快照，计算可解释的轮动观察分。"""
    import akshare as ak
    raw = ak.stock_board_industry_summary_ths()
    if raw is None or raw.empty:
        return []
    # AKShare 文档字段：板块、涨跌幅、净流入、上涨家数、下跌家数、总成交额
    aliases = {
        "sector": ["板块", "行业", "名称"],
        "change_pct": ["涨跌幅", "涨跌幅(%)", "涨幅"],
        "net_inflow": ["净流入", "资金净流入", "净流入(亿)"],
        "up_count": ["上涨家数", "上涨数"],
        "down_count": ["下跌家数", "下跌数"],
        "amount": ["总成交额", "成交额(亿)", "成交额"],
    }
    cols = {}
    for key, candidates in aliases.items():
        cols[key] = next((c for c in candidates if c in raw.columns), None)
    if not cols["sector"] or not cols["change_pct"]:
        raise ValueError(f"板块接口字段发生变化：{list(raw.columns)}")
    df = pd.DataFrame()
    df["sector"] = raw[cols["sector"]].astype(str)
    for key in ("change_pct", "net_inflow", "up_count", "down_count", "amount"):
        col = cols[key]
        df[key] = pd.to_numeric(raw[col], errors="coerce") if col else np.nan
    breadth = df.up_count / (df.up_count + df.down_count).replace(0, np.nan)
    # 截面百分位标准化，避免不同量纲直接相加
    def pct_rank(series):
        return series.rank(pct=True).fillna(0.5) * 100
    df["rotation_score"] = (0.45 * pct_rank(df.change_pct) +
                            0.35 * pct_rank(df.net_inflow) +
                            0.20 * pct_rank(breadth))
    df["breadth_pct"] = breadth * 100
    df = df.sort_values("rotation_score", ascending=False)
    result = []
    for r in df.head(80).itertuples(index=False):
        result.append({
            "sector": str(r.sector),
            "change_pct": round(float(r.change_pct), 2) if pd.notna(r.change_pct) else None,
            "net_inflow": round(float(r.net_inflow), 2) if pd.notna(r.net_inflow) else None,
            "up_count": int(r.up_count) if pd.notna(r.up_count) else None,
            "down_count": int(r.down_count) if pd.notna(r.down_count) else None,
            "breadth_pct": round(float(r.breadth_pct), 1) if pd.notna(r.breadth_pct) else None,
            "amount": round(float(r.amount), 2) if pd.notna(r.amount) else None,
            "rotation_score": round(float(r.rotation_score), 1),
        })
    return result
