# 20일선 우상향 눌림목 종목 발굴 웹앱

## 실행 방법 (Windows / Mac)
1. Python 3.10 이상 설치
2. 터미널(Windows는 PowerShell 또는 명령 프롬프트)에서 이 폴더로 이동
3. 아래 명령 실행

```bash
pip install -r requirements.txt
streamlit run app.py
```

브라우저에서 보통 `http://localhost:8501` 주소로 앱이 열립니다.

## 검색 조건
- KOSPI/KOSDAQ 선택
- 종목 수 제한 또는 전체 검색
- 20일선 최근 5거래일 우상향
- 60일선 최근 10거래일 하락 아님
- 종가와 20일선 이격도 설정 범위
- 최근 10거래일 고점 대비 1.5~10% 조정
- 최근 5일 평균 거래량이 직전 15일 평균보다 감소
- RSI(14) 설정 범위

## 데이터와 한계
FinanceDataReader를 통해 종목 목록 및 일봉 데이터를 조회합니다. 외부 데이터 제공처의 응답 상태, 데이터 지연/누락, 호출 제한에 따라 검색 시간이 길어지거나 일부 종목이 누락될 수 있습니다. 검색은 실시간 매매 신호가 아니며 주문을 실행하지 않습니다.

## 웹에 배포
Streamlit Community Cloud에 GitHub 저장소를 연결하고 `app.py`를 메인 파일로 지정하면 공개 URL로 실행할 수 있습니다. `app.py`와 `requirements.txt`를 저장소 루트에 올리면 됩니다.
