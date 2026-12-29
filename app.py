import streamlit as st
import FinanceDataReader as fdr
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
import time

st.set_page_config(page_title="20일선 눌림목 종목 발굴", page_icon="📈", layout="wide")

st.title("📈 20일선 우상향 · 눌림목 종목 발굴")
st.caption("코스피·코스닥 기술적 조건 검색 | 일봉 기준 | 투자 판단 보조 도구")

with st.sidebar:
    st.header("검색 설정")
    markets = st.multiselect("시장", ["KOSPI", "KOSDAQ"], default=["KOSPI", "KOSDAQ"])
    universe_size = st.selectbox("검색 종목 수", [100, 300, 500, 1000, 0], index=2,
                                 format_func=lambda x: "전체" if x == 0 else f"거래대금 상위 {x}개")
    gap_low = st.slider("20일선 이격도 하한 (%)", -8.0, 0.0, -3.0, 0.5)
    gap_high = st.slider("20일선 이격도 상한 (%)", 0.0, 8.0, 3.0, 0.5)
    rsi_low, rsi_high = st.slider("RSI 범위", 20, 80, (40, 65))
    min_price = st.number_input("최저 주가 (원)", min_value=0, value=1000, step=500)
    max_price = st.number_input("최고 주가 (원, 0=제한 없음)", min_value=0, value=0, step=10000)
    workers = st.select_slider("동시 조회 수", options=[2, 4, 6, 8], value=4)
    run = st.button("🔎 종목 발굴 시작", type="primary", use_container_width=True)

st.info(
    "기본 조건: 20일선 상승(최근 5거래일 전보다 높음), 60일선 하락 아님, "
    "종가가 20일선 ±3% 이내, 최근 고점 대비 조정, 조정 구간 거래량 감소, RSI 40~65."
)

@st.cache_data(ttl=3600, show_spinner=False)
def load_listing():
    df = fdr.StockListing("KRX")
    if df is None or df.empty:
        raise RuntimeError("종목 목록을 가져오지 못했습니다.")
    # FinanceDataReader KRX listing normally provides Code, Name, Market and Marcap.
    df["Code"] = df["Code"].astype(str).str.zfill(6)
    return df

def rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))

@st.cache_data(ttl=1800, show_spinner=False)
def fetch_history(code, start_date):
    df = fdr.DataReader(code, start_date)
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.rename(columns=str.title)
    required = ["Close", "Volume"]
    if not all(c in df.columns for c in required):
        return pd.DataFrame()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df

def analyse_one(row, start_date, gap_low, gap_high, rsi_low, rsi_high, min_price, max_price):
    code, name, market = row["Code"], row["Name"], row["Market"]
    try:
        d = fetch_history(code, start_date)
        if len(d) < 75:
            return None
        close = d["Close"].astype(float)
        vol = d["Volume"].astype(float)
        ma5 = close.rolling(5).mean()
        ma20 = close.rolling(20).mean()
        ma60 = close.rolling(60).mean()
        r = rsi(close)
        last = float(close.iloc[-1])
        if last < min_price or (max_price > 0 and last > max_price):
            return None
        m20 = float(ma20.iloc[-1])
        gap = (last / m20 - 1) * 100
        slope20 = m20 - float(ma20.iloc[-6])
        slope60 = float(ma60.iloc[-1]) - float(ma60.iloc[-11])
        if not (slope20 > 0 and slope60 >= 0 and gap_low <= gap <= gap_high):
            return None

        # 최근 10거래일 고점 대비 2~10% 조정 상태
        high10 = float(d["High"].tail(10).max()) if "High" in d.columns else float(close.tail(10).max())
        pullback = (last / high10 - 1) * 100
        if not (-10.0 <= pullback <= -1.5):
            return None

        # 최근 5일 평균 거래량이 직전 15일 평균보다 감소
        vol5 = float(vol.tail(5).mean())
        vol_prev15 = float(vol.iloc[-20:-5].mean())
        if not (vol_prev15 > 0 and vol5 <= vol_prev15 * 0.95):
            return None

        rv = float(r.iloc[-1]) if pd.notna(r.iloc[-1]) else np.nan
        if not (rsi_low <= rv <= rsi_high):
            return None

        # 양봉 전환 또는 전일 대비 종가 상승은 가점, 필수 조건은 아님
        day_change = (last / float(close.iloc[-2]) - 1) * 100
        above60 = last >= float(ma60.iloc[-1])
        score = 0
        score += 30 if -1.5 <= gap <= 1.5 else 20
        score += 20 if slope20 > 0 else 0
        score += 15 if vol5 <= vol_prev15 * 0.8 else 10
        score += 15 if 45 <= rv <= 60 else 8
        score += 10 if day_change > 0 else 0
        score += 10 if above60 else 0

        # 단순 참고 가격대: 20일선 인근 진입, 20일선/최근 저점 이탈 시 재검토
        support = min(m20, float(d["Low"].tail(10).min()) if "Low" in d.columns else m20)
        stop = support * 0.97
        target1 = last * 1.05
        target2 = last * 1.10
        return {
            "종목코드": code, "종목명": name, "시장": market,
            "종가": round(last), "20일선": round(m20),
            "20일선 이격도(%)": round(gap, 2),
            "최근고점 대비(%)": round(pullback, 2),
            "RSI(14)": round(rv, 1),
            "거래량 감소율(%)": round((1 - vol5 / vol_prev15) * 100, 1),
            "등락률(%)": round(day_change, 2),
            "점수": score, "참고 지지선": round(support),
            "참고 손절선": round(stop), "목표 +5%": round(target1),
            "목표 +10%": round(target2), "기준일": d.index[-1].strftime("%Y-%m-%d")
        }
    except Exception:
        return None

if run:
    if not markets:
        st.warning("검색할 시장을 하나 이상 선택하세요.")
        st.stop()
    progress = st.progress(0)
    status = st.empty()
    try:
        listing = load_listing()
        listing = listing[listing["Market"].isin(markets)].copy()
        # 우선 거래대금이 있는 경우 거래대금 순, 없으면 시가총액 순으로 제한
        sort_col = "Amount" if "Amount" in listing.columns else ("Marcap" if "Marcap" in listing.columns else None)
        if sort_col:
            listing[sort_col] = pd.to_numeric(listing[sort_col], errors="coerce")
            listing = listing.sort_values(sort_col, ascending=False, na_position="last")
        if universe_size:
            listing = listing.head(universe_size)
        start_date = (datetime.now() - timedelta(days=210)).strftime("%Y-%m-%d")
        rows = listing[["Code", "Name", "Market"]].to_dict("records")
        results = []
        total = len(rows)
        status.write(f"종목 목록 {total:,}개 조회 준비 완료. 데이터 수집 중…")
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(analyse_one, row, start_date, gap_low, gap_high,
                                   rsi_low, rsi_high, min_price, max_price) for row in rows]
            for i, future in enumerate(as_completed(futures), 1):
                item = future.result()
                if item:
                    results.append(item)
                if i % 10 == 0 or i == total:
                    progress.progress(i / total)
                    status.write(f"분석 진행: {i:,}/{total:,} | 조건 충족: {len(results)}개")
        if results:
            out = pd.DataFrame(results).sort_values(["점수", "20일선 이격도(%)"], ascending=[False, True])
            st.success(f"검색 완료: 조건에 맞는 종목 {len(out)}개")
            st.dataframe(out, use_container_width=True, hide_index=True)
            st.download_button("📥 검색 결과 CSV 다운로드",
                               out.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig"),
                               file_name=f"20일선_눌림목_{datetime.now():%Y%m%d}.csv",
                               mime="text/csv")
            st.subheader("상위 후보")
            st.bar_chart(out.head(15).set_index("종목명")["점수"])
        else:
            st.warning("현재 설정으로 조건을 충족한 종목이 없습니다. 이격도·RSI 범위를 넓히거나 검색 종목 수를 늘려보세요.")
    except Exception as e:
        st.error(f"검색 중 오류가 발생했습니다: {e}")
        st.caption("네트워크 또는 데이터 제공처 응답 문제일 수 있습니다. 잠시 후 다시 시도해 주세요.")
else:
    st.subheader("사용 방법")
    st.markdown("""
1. 왼쪽에서 코스피·코스닥과 검색 범위를 선택합니다.
2. **종목 발굴 시작**을 누르면 최근 약 7개월 일봉을 내려받아 조건을 검사합니다.
3. 결과를 점수순으로 확인하고 CSV로 저장할 수 있습니다.
""")
    st.warning("본 앱은 실시간 호가·체결 기반이 아닌 일봉 데이터 기반 스크리너입니다. 데이터 제공처 지연·누락·수정에 따라 결과가 달라질 수 있으며, 매수·매도 주문은 실행하지 않습니다.")

st.divider()
st.caption("주의: 기술적 조건을 만족해도 수익을 보장하지 않습니다. 거래정지·관리·상장폐지 위험, 실적·공시·테마 급등 여부를 별도로 확인하세요. 참고 지지선·손절선·목표가는 기계적으로 계산한 참고값입니다.")
