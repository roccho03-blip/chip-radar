from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
import akshare as ak
import pandas as pd
import numpy as np

BASE = Path(__file__).resolve().parent
app = FastAPI(title="筹码雷达", version="3.2")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

@app.get("/", response_class=HTMLResponse)
def home():
    return (BASE / "static" / "index.html").read_text(encoding="utf-8")

@app.get("/api/health")
def health():
    return {"ok": True, "version": "3.2"}

def analyze(code: str):
    try:
        df = ak.stock_zh_a_hist(symbol=code, period="daily", start_date="20250101",
                                end_date=pd.Timestamp.today().strftime("%Y%m%d"),
                                adjust="qfq")
        if df is None or len(df) < 60:
            raise ValueError("历史数据不足60个交易日")
        df = df.tail(250).copy()
        close = pd.to_numeric(df["收盘"], errors="coerce").dropna()
        volume = pd.to_numeric(df["成交量"], errors="coerce").reindex(close.index).fillna(0)
        last = float(close.iloc[-1])
        ma20 = float(close.rolling(20).mean().iloc[-1])
        ma60 = float(close.rolling(60).mean().iloc[-1])
        change = float((close.iloc[-1] / close.iloc[-2] - 1) * 100)
        # 以成交量加权收盘价构造近似筹码分布；不是交易所真实持仓数据
        hist = pd.to_numeric(df["收盘"], errors="coerce")
        weights = pd.to_numeric(df["成交量"], errors="coerce").fillna(0)
        low, high = float(hist.min()), float(hist.max())
        bins = np.linspace(low, high, 31)
        idx = np.clip(np.digitize(hist, bins) - 1, 0, 29)
        chip = np.zeros(30)
        for i, w in zip(idx, weights):
            chip[int(i)] += float(w)
        total = chip.sum()
        peak = int(chip.argmax())
        concentration = float(chip.max() / total * 100) if total else 0
        support = float((bins[peak] + bins[peak+1]) / 2)
        score = 50 + (10 if last > ma20 else -8) + (10 if ma20 > ma60 else -8) + min(concentration, 20)
        score = round(max(0, min(100, score)), 1)
        signal = "偏强观察" if score >= 65 else ("谨慎观察" if score >= 45 else "偏弱观察")
        return {"code": code, "price": round(last,2), "change": round(change,2),
                "ma20": round(ma20,2), "ma60": round(ma60,2),
                "concentration": round(concentration,2), "chip_peak": round(support,2),
                "score": score, "signal": signal, "samples": len(df)}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"行情获取或分析失败：{str(e)[:180]}")

@app.get("/api/analyze/{code}")
def api_analyze(code: str):
    code = code.strip()
    if len(code) != 6 or not code.isdigit() or code.startswith(("4","8")):
        raise HTTPException(status_code=400, detail="请输入沪深A股6位股票代码，暂不支持北交所")
    return analyze(code)
