from __future__ import annotations
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
import time
from pathlib import Path
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from engine import fetch_universe, fetch_history, analyze_stock, make_weekly, backtest_signals, fetch_sector_rotation

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
app=FastAPI(title="筹码雷达 API", version="4.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
_CACHE={}; CACHE_TTL=1800

def cached(key, fn, ttl=CACHE_TTL):
    now=time.time(); item=_CACHE.get(key)
    if item and now-item[0]<ttl: return item[1]
    value=fn(); _CACHE[key]=(now,value); return value

@app.get("/")
def home(): return FileResponse(STATIC_DIR / "index.html")

@app.get("/manifest.webmanifest")
def manifest(): return FileResponse(STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")

@app.get("/sw.js")
def sw(): return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript")

@app.get("/api/health")
def health(): return {"ok":True,"version":"4.0","data":"AKShare（请求时获取）"}

@app.get("/api/universe")
def universe():
    try:
        df=cached("universe",fetch_universe,900)
        return {"count":len(df),"stocks":df.to_dict("records")}
    except Exception as e: raise HTTPException(502,f"获取股票池失败：{e}")

def scan_one(row, start, end, period):
    time.sleep(.12)  # 温和限速，降低上游接口压力
    df=fetch_history(row.code,start,end)
    if period=="周线": df=make_weekly(df)
    if len(df)<(60 if period=="周线" else 250): return None
    return analyze_stock(row.code,row.name,df,row.industry)

@app.get("/api/scan")
def scan(limit:int=Query(100,ge=1,le=6000), period:str=Query("日线",pattern="^(日线|周线)$")):
    try:
        uni=cached("universe",fetch_universe,900).head(limit)
        start=date.today()-timedelta(days=600); end=date.today()
        results=[]; errors=0
        # 并发限制为 3；全市场建议分批扫描，避免对免费数据源造成过大压力
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(scan_one,row,start,end,period) for row in uni.itertuples(index=False)]
            for f in as_completed(futures):
                try:
                    v=f.result()
                    if v: results.append(v)
                except Exception: errors+=1
        results.sort(key=lambda x:x["score"],reverse=True)
        return {"requested":len(uni),"valid":len(results),"errors":errors,"period":period,"results":results}
    except Exception as e: raise HTTPException(502,f"扫描失败：{e}")


@app.get("/api/rotation")
def rotation(limit:int=Query(15,ge=5,le=50)):
    """行业轮动快照：使用公开板块涨幅、净流入和上涨家数构建观察分。"""
    try:
        data=cached("sector_rotation",fetch_sector_rotation,300)
        return {"count":len(data),"as_of":date.today().isoformat(),"sectors":data[:limit],
                "method":"涨幅/净流入/上涨家数综合观察分；不是逐笔资金或真实筹码迁移"}
    except Exception as e:
        raise HTTPException(502,f"板块轮动数据获取失败：{e}")

@app.get("/api/stock/{code}")
def stock(code:str, period:str=Query("日线",pattern="^(日线|周线)$")):
    if not (code.isdigit() and len(code)==6 and code.startswith(("60","68","00","30"))):
        raise HTTPException(400,"仅支持沪深A股代码")
    try:
        uni=cached("universe",fetch_universe,900)
        hit=uni[uni.code==code]
        if hit.empty: raise HTTPException(404,"股票不存在或已被过滤")
        row=hit.iloc[0]; df=fetch_history(code,date.today()-timedelta(days=800),date.today())
        if period=="周线": df=make_weekly(df)
        result=analyze_stock(code,row["name"],df,row.get("industry","未知"))
        return {"analysis":result,"history":df.tail(260).assign(date=lambda x:x.date.dt.strftime("%Y-%m-%d")).to_dict("records")}
    except HTTPException: raise
    except Exception as e: raise HTTPException(502,f"个股数据获取失败：{e}")

@app.get("/api/backtest/{code}")
def backtest(code:str):
    try:
        df=fetch_history(code,date.today()-timedelta(days=1600),date.today())
        if len(df)<280: raise HTTPException(422,"历史数据不足，至少需要约250个交易日及未来观察区间")
        return backtest_signals(df)
    except HTTPException: raise
    except Exception as e: raise HTTPException(502,f"回测失败：{e}")
