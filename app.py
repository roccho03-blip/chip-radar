import streamlit as st
import pandas as pd
import numpy as np
from datetime import date, timedelta
from engine import analyze_stock, fetch_universe, fetch_history, make_weekly

st.set_page_config(page_title="筹码雷达 V2", page_icon="📡", layout="wide")
st.title("📡 筹码雷达 V2")
st.caption("沪深A股 · 日线主分析 · 周线辅助 · 量价与估算筹码结构（非投资建议）")

with st.sidebar:
    st.header("扫描设置")
    mode = st.radio("数据模式", ["真实行情（AKShare）", "内置演示数据"])
    period = st.radio("分析周期", ["日线", "周线"])
    min_days = st.slider("最低历史交易日", 60, 500, 250, 10)
    top_n = st.slider("展示数量", 5, 100, 30, 5)
    st.caption("排除名称含 ST、*ST；排除北交所代码。")

@st.cache_data(ttl=3600, show_spinner=False)
def load_demo():
    rng = np.random.default_rng(19)
    rows = []
    for i in range(30):
        n = 300
        ret = rng.normal(0.0005, 0.018, n)
        close = 10 * np.exp(np.cumsum(ret))
        op = close * (1 + rng.normal(0, .006, n))
        hi = np.maximum(op, close) * (1 + rng.uniform(0, .015, n))
        lo = np.minimum(op, close) * (1 - rng.uniform(0, .015, n))
        vol = rng.lognormal(14, .35, n)
        turn = rng.uniform(.3, 3.5, n)
        df = pd.DataFrame({"date": pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=n),
                           "open":op,"high":hi,"low":lo,"close":close,
                           "volume":vol,"amount":vol*close,"turnover":turn})
        rows.append((f"DEMO{i+1:03d}", f"演示股票{i+1}", df))
    return rows

if mode == "内置演示数据":
    stock_rows = load_demo()
else:
    if st.button("获取沪深A股股票池", type="primary"):
        st.session_state["universe"] = fetch_universe()
    stock_rows = []
    if "universe" in st.session_state:
        uni = st.session_state["universe"]
        st.success(f"股票池获取成功：{len(uni)} 只（已过滤ST及北交所）")
        codes = st.multiselect("选择测试股票（先少量验证，避免请求过多）",
                               options=uni["code"].tolist(),
                               default=uni["code"].head(min(5, len(uni))).tolist(),
                               format_func=lambda x: f"{x} · {uni.loc[uni.code==x,'name'].iloc[0]}")
        if st.button("下载所选股票历史行情"):
            for code in codes:
                name = uni.loc[uni.code==code, "name"].iloc[0]
                with st.spinner(f"下载 {code} {name} ..."):
                    hist = fetch_history(code, date.today()-timedelta(days=600), date.today())
                    if len(hist) >= min_days:
                        stock_rows.append((code, name, hist))
                    else:
                        st.warning(f"{code} 历史数据不足 {min_days} 个交易日")
            st.session_state["hist_rows"] = stock_rows
        stock_rows = st.session_state.get("hist_rows", [])

if stock_rows:
    results = []
    for code, name, df in stock_rows:
        if period == "周线":
            df = make_weekly(df)
        if len(df) < (40 if period == "周线" else min_days):
            continue
        results.append(analyze_stock(code, name, df))
    if results:
        out = pd.DataFrame(results).sort_values("score", ascending=False)
        c1,c2,c3 = st.columns(3)
        c1.metric("有效样本", len(out))
        c2.metric("集中型", int((out.state=="集中").sum()))
        c3.metric("松动型", int((out.state=="松动").sum()))
        st.subheader("扫描结果")
        st.dataframe(out.head(top_n), use_container_width=True, hide_index=True)
        pick = st.selectbox("查看个股筹码结构", out.code.tolist(),
                            format_func=lambda x: f"{x} · {out.loc[out.code==x,'name'].iloc[0]}")
        row = next(x for x in stock_rows if x[0] == pick)
        detail = make_weekly(row[2]) if period=="周线" else row[2]
        st.subheader(f"{pick} · {row[1]}")
        st.line_chart(detail.set_index("date")[["close"]])
        st.bar_chart(detail.set_index("date")[["volume"]])
        st.json(analyze_stock(pick, row[1], detail))
else:
    st.info("选择“内置演示数据”可立即体验；真实行情模式先获取股票池，再选择少量股票下载历史数据。")
