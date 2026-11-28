# 이식케어 (Streamlit)

장기이식 환자 자기관리 + 이식센터 코디네이터 화면. 교육용 프로토타입이며 판정은 진료를 대신하지 않습니다.

## 파일
- `app.py` : 화면
- `engine.py` : 판정 규칙 (기준값은 맨 위 CFG 한곳에 모음, 생성형 AI 사용 안 함)
- `requirements.txt`, `.streamlit/config.toml`

## 내 컴퓨터에서 실행
```
pip install -r requirements.txt
streamlit run app.py
```

## 공개 링크로 배포 (Streamlit Community Cloud, 무료)
1. GitHub에 새 저장소(Public)를 만들고 이 폴더의 파일을 모두 올린다 (`.streamlit` 폴더 포함).
2. https://share.streamlit.io 에 GitHub 계정으로 로그인 → Create app → 저장소 선택, Main file path = `app.py` → Deploy.
3. 1~2분 뒤 `https://<이름>.streamlit.app` 주소가 생긴다.

## 참고
- 기록은 서버에 저장되지 않는다. '기록 관리'에서 JSON 파일로 저장했다가 다시 불러온다.
- 이식센터 화면의 다른 환자는 예시이고, 앱으로 기록 중인 사람만 실제 기록과 연결된다.
- 판정 검증: 앱의 '특수 상황 검증' 화면, 또는 `python -c "from engine import *; print(run_validation('2026-11-27'))"`.
