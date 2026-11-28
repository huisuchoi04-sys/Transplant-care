"""이식케어: 장기이식 환자 자기관리 + 이식센터 코디네이터 화면 (교육용 프로토타입)."""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd
import streamlit as st

from engine import (ACT, CENTER_KEYS, CFG, LVT, RANK, SX, VP, add_d, avg, baseline, check_due, diff_d,
                    evaluate, lab_alerts, run_validation, sd, symptoms, vp_records)

st.set_page_config(page_title="이식케어", page_icon="🫀", layout="wide")
KST = ZoneInfo("Asia/Seoul")


def now():
    return datetime.now(KST)


def today():
    return now().date().isoformat()


def now_hm():
    return now().strftime("%H:%M")


def md(s):
    m, d = s[5:7], s[8:10]
    return f"{int(m)}/{int(d)}"


# ---------------- 장기별 설정 ----------------
ORG = {
    "kidney": {"ko": "신장", "fields": [("weight", "체중", "kg", 0.1), ("urine", "하루 소변량", "mL", 50.0), ("sbp", "수축기 혈압", "mmHg", 1.0),
                                       ("dbp", "이완기 혈압", "mmHg", 1.0), ("temp", "체온", "℃", 0.1)],
               "meds": [("타크로리무스", "면역억제제", ["09:00", "21:00"]), ("마이코페놀레이트", "면역억제제", ["09:00", "21:00"]), ("프레드니솔론", "스테로이드", ["09:00"])],
               "labs": [("tac", "타크로리무스 농도(C0)", "ng/mL"), ("cr", "크레아티닌", "mg/dL")]},
    "liver": {"ko": "간", "fields": [("weight", "체중", "kg", 0.1), ("temp", "체온", "℃", 0.1)],
              "meds": [("타크로리무스", "면역억제제", ["09:00", "21:00"]), ("엔테카비르", "B형간염 재발 예방", ["09:00"])],
              "labs": [("tac", "타크로리무스 농도(C0)", "ng/mL"), ("afp", "AFP(간암 표지자)", "ng/mL")]},
    "heart": {"ko": "심장", "fields": [("weight", "체중", "kg", 0.1), ("hr", "안정 시 맥박", "회/분", 1.0), ("sbp", "수축기 혈압", "mmHg", 1.0),
                                      ("dbp", "이완기 혈압", "mmHg", 1.0), ("temp", "체온", "℃", 0.1)],
              "meds": [("타크로리무스", "면역억제제", ["09:00", "21:00"]), ("마이코페놀레이트", "면역억제제", ["09:00", "21:00"]), ("아스피린", "동반 약물", ["09:00"])],
              "labs": [("tac", "타크로리무스 농도(C0)", "ng/mL")]},
    "lung": {"ko": "폐", "fields": [("fev1", "가정 폐활량 FEV1", "L", 0.01), ("temp", "체온", "℃", 0.1)],
             "meds": [("타크로리무스", "면역억제제", ["09:00", "21:00"]), ("마이코페놀레이트", "면역억제제", ["09:00", "21:00"]), ("발간시클로비르", "감염 예방", ["09:00"])],
             "labs": [("tac", "타크로리무스 농도(C0)", "ng/mL")]},
}
PHASES = [(0, 90, "이식 후 3개월까지", "면역력이 가장 낮은 시기입니다. 외출 시 꼭 마스크를 쓰고, 걷기 같은 유산소 운동으로 체력을 관리하세요.", "매일 기록", [0, 1, 2, 3, 4, 5, 6]),
          (90, 365, "3개월 ~ 1년", "마스크는 미세먼지·황사 날에만 써도 됩니다. 귀가하면 꼭 손을 씻으세요.", "주 3회 기록 (월·수·금)", [0, 2, 4]),
          (365, 10 ** 9, "1년 이후", "이식센터가 안내하는 정기검진을 꼭 챙기세요. 오래될수록 복약이 느슨해지기 쉬워요.", "주 2회 기록 (월·목)", [0, 3])]
RULES10 = ["약은 약속한 시간에 복용한다.", "이식 후 최소 3개월까지는 외출 시 마스크를 착용한다.", "38.3도 이상의 열이 나면 응급실에 방문한다.", "적당한 운동을 한다.",
           "규칙적인 식사와 충분한 수분섭취를 한다.", "염색, 파마, 치과진료 전에 반드시 의료진과 상의한다.", "애완동물 키우기 및 화분가꾸기 등은 하지 않는다.",
           "음주와 흡연은 피한다.", "자몽 및 자몽 주스는 절대 먹지 않는다.", "인삼과 같은 건강보조식품을 먹지 않는다."]
FOOD = [(["자몽"], "er", "드시면 안 돼요", "면역억제제(타크로리무스) 농도를 올립니다. 허가사항에도 '피할 것'으로 적혀 있어요. (FDA 허가사항)"),
        (["진통제", "소염", "이부프로펜", "나프록센", "부루펜", "감기약"], "call", "먹기 전에 이식센터에 물어보세요", "소염진통제는 이식 신장에 부담을 줄 수 있어 피하도록 권고됩니다. (Jeong 2021)"),
        (["인삼", "홍삼", "건강보조", "영양제", "한약", "즙"], "call", "먹기 전에 이식센터에 물어보세요", "이식센터 생활수칙에서 먹지 않도록 안내합니다. (국내 센터 10계명)"),
        (["백신", "예방접종"], "call", "맞기 전에 이식센터에 물어보세요", "면역억제제 복용 중에는 생백신을 피해야 합니다. (FDA 허가사항)"),
        (["술", "음주", "맥주", "소주", "담배"], "warn", "피해 주세요", "음주와 흡연은 피하는 것이 생활수칙입니다. (국내 센터 10계명)"),
        (["염색", "파마", "치과"], "call", "하기 전에 의료진과 상의하세요", "감염 위험 때문에 미리 알리도록 안내합니다. (국내 센터 10계명)")]
GUIDE = {
    "kidney": {"feat": [("거부반응을 몸으로 잘 못 느껴요", "신장 거부반응은 증상보다 크레아티닌 상승이나 소변량·체중 변화로 먼저 드러나는 경우가 많아요. 그래서 매일 숫자를 재요.", "[10][11]"),
                        ("BK 바이러스는 신장이식만의 문제예요", "BK 바이러스 신병증은 이식 신장을 일찍 잃게 만들 수 있어요. 국제 지침은 9개월까지 매달, 이후 2년까지 3개월마다 혈액검사를 권고해요.", "[35]"),
                        ("암, 특히 피부암 위험이 높아요", "신장이식 환자의 암 발생은 일반인의 2~3배이고 피부암이 가장 흔해요. SPF 30 이상 자외선차단제를 바르고 이상한 점은 바로 진료받으세요.", "[37]")],
               "risk": [(0, 30, "수술 부위·요로 감염, 병원 감염", "[36]"), (30, 180, "면역억제가 가장 강한 시기: CMV 같은 기회감염 최다, BK 바이러스 매달 검사", "[36][35]"),
                        (180, 365, "급성 거부반응 위험이 아직 높음: 체중·소변량·크레아티닌 확인", "[10]"), (365, 10 ** 9, "복약이 느슨해지기 쉬움, 이식 후 당뇨·피부암 등 장기 합병증", "[3][37][38]")],
               "checks": [("BK 바이러스 혈액검사", "9개월까지 매달 → 2년까지 3개월마다", "[35]"), ("피부 검진", "정기적으로 (센터 안내에 따름)", "[37]")]},
    "liver": {"feat": [("가장 흔한 합병증은 담도(쓸개관) 문제예요", "뇌사자 간이식의 10~15%, 생체 간이식에서는 더 많이 생겨요. 면역억제제 때문에 열이나 통증 없이 간수치만 오를 수도 있어 피검사를 빠뜨리면 안 돼요.", "[33]"),
                       ("B형간염 재발 예방약은 평생 먹어요", "예방하지 않으면 80~100% 재발해요. 항바이러스제(+면역글로불린)로 90% 넘게 막을 수 있으니 임의로 끊지 마세요.", "[34]"),
                       ("간암으로 이식받았다면 재발 추적이 필요해요", "AFP와 CT·MRI를 6~12개월마다 받아요.", "[24]")],
              "risk": [(0, 30, "수술 관련 감염, 담즙 누출", "[33][36]"), (30, 180, "기회감염 최다, 담도 협착이 생기기 쉬운 시기", "[33][36]"),
                       (180, 365, "담도 협착·거부반응: 황달·변 색 확인", "[16][33]"), (365, 10 ** 9, "B형간염·간암 재발 추적, 복약 지속", "[24][34]")],
              "checks": [("AFP·CT/MRI (간암 이식 시)", "6~12개월마다", "[24]"), ("B형간염 바이러스 검사 (B형간염 이식 시)", "센터 일정에 따름", "[34]")]},
    "heart": {"feat": [("이식 심장은 신경이 끊겨 있어요", "안정 시 맥박이 90~110회로 원래 빠르고, 운동을 시작해도 맥박이 천천히 올라가고 천천히 내려와요. 그래서 맥박만으로 운동 강도를 판단하기 어려워요.", "[29]"),
                       ("가슴 통증 없이 오는 혈관병(CAV)", "이식 후 1년 8%, 5년 30%, 10년 50%에서 생기고 1년 이후 사망의 주요 원인이에요. 흉통이 없을 수 있어서 숨참·피로가 신호가 될 수 있고, 매년 혈관 검사를 받아요.", "[30][39]"),
                       ("거부반응은 첫 1년에 가장 많아요", "숨참·부종·체중 증가·맥박 변화를 매일 확인하세요.", "[13][27]")],
              "risk": [(0, 30, "수술 관련 감염, 이식 심장 기능 회복기", "[36]"), (30, 180, "급성 거부반응·기회감염 최다", "[36]"),
                       (180, 365, "거부반응 위험 지속", "[13]"), (365, 10 ** 9, "흉통 없는 혈관병(CAV)·암, 매년 혈관 검사", "[30][39]")],
              "checks": [("관상동맥 혈관 검사", "매년 또는 2년마다", "[39]")]},
    "lung": {"feat": [("고형장기 이식 중 장기 생존이 가장 어려워요", "5년 생존율이 폐 53%로 심장 75%, 간 71%보다 낮아요. 그래서 작은 변화도 일찍 잡아야 해요.", "[32]"),
                      ("만성 거부반응(CLAD)이 가장 큰 위협이에요", "5년 안에 약 절반에서 생겨요. FEV1이 기준선보다 20% 이상 3주 넘게 떨어지면 CLAD로 진단하고, 10%만 떨어져도 원인 검사를 시작해요.", "[31]"),
                      ("위산 역류가 이식 폐를 상하게 할 수 있어요", "폐이식 후 역류는 약 75%로 흔해요. 신물·식후 기침을 알려 주세요.", "[32]")],
             "risk": [(0, 30, "수술 관련·폐렴 감염", "[36]"), (30, 180, "기회감염 최다, 급성 거부반응", "[36]"),
                      (180, 365, "FEV1 기준선 확정 시기: 매일 측정 유지", "[15][31]"), (365, 10 ** 9, "만성 거부반응(CLAD): FEV1 추세 관찰", "[31]")],
             "checks": [("병원 폐기능검사", "센터 일정에 따름", "[15]"), ("역류 검사", "역류 증상이 있으면 외래에서 문의", "[32]")]},
}
SRC = {"[2]": "KDIGO 2009", "[3]": "Butler 2004", "[4]": "Pinsky 2009", "[9]": "KDIGO 2021", "[10]": "UC Davis", "[11]": "Johns Hopkins", "[12]": "Emory",
       "[13]": "Cleveland Clinic", "[14]": "URMC", "[15]": "UW Medicine", "[16]": "MGH", "[20]": "Bjortuft 1993", "[21]": "FDA 허가사항", "[22]": "Hochleitner 2001",
       "[23]": "Jeong 2021", "[24]": "BMJ Best Practice", "[25]": "OHSU", "[26]": "국내 센터 10계명", "[27]": "UW Medicine", "[28]": "Dartmouth",
       "[29]": "OpenAnesthesia", "[30]": "Skorić 2014", "[31]": "ISHLT CLAD 기준", "[32]": "Hathorn 2017", "[33]": "담도 합병증 리뷰", "[34]": "Roche 2015",
       "[35]": "TTS BK 지침 2024", "[36]": "Fishman 감염 시기표", "[37]": "NKF·신장이식 암 위험", "[38]": "Imperial NHS", "[39]": "CAV 감시 지침",
       "[40]": "이식 임상시험 거부반응 기준", "[41]": "Christina 2014"}
LV_ICON = {"none": "⚪", "hold": "🔘", "ok": "🟢", "warn": "🟡", "call": "🟠", "er": "🔴"}


def src_text(s):
    import re
    out = re.sub(r"\[(\d+)\]", lambda m: SRC.get(m.group(0), m.group(0)) + " · ", s)
    return out.strip(" ·")


# ---------------- 상태 ----------------
def blank():
    return {"onboarded": False, "organ": None, "txDate": add_d(today(), -186), "name": "", "center": "", "phone": "", "meds": [], "taken": {},
            "records": {}, "labs": [], "target": [5.0, 10.0], "nextLab": "", "lastCheck": {}, "cfg": {}, "msgs": [], "orders": [], "log": [], "demo": None}


if "S" not in st.session_state:
    st.session_state.S = blank()
S = st.session_state.S


def day_no():
    return diff_d(S["txDate"], today())


def phase():
    d = day_no()
    return next((p for p in PHASES if p[0] <= d < p[1]), PHASES[0])


def doses(d):
    out = []
    for mi, m in enumerate(S["meds"]):
        for t in m["times"]:
            out.append({"mi": mi, "t": t, "m": m, "key": f"{d}|{mi}|{t}"})
    return sorted(out, key=lambda x: x["t"])


def missed(d):
    if S["demo"] and S["demo"].get("missed") is not None and d == today():
        return S["demo"]["missed"]
    lim = now_hm() if d == today() else "99:99"
    return [f"{x['t']} {x['m']['n']}" for x in doses(d) if x["m"]["t"] == "면역억제제" and x["t"] <= lim and not S["taken"].get(x["key"])]


def adherence(d):
    lim = now_hm() if d == today() else "99:99"
    ds = [x for x in doses(d) if x["t"] <= lim]
    if not ds:
        return None
    return sum(1 for x in ds if S["taken"].get(x["key"])) / len(ds)


def eval_day(d):
    return evaluate(S["organ"], S["records"], d, missed=missed(d) if d == today() else None, center=S["cfg"])


def alerts():
    return lab_alerts(S["organ"], S["labs"], S["target"], S["lastCheck"], day_no(), today())


def load_vp(pid):
    p = next(v for v in VP if v["id"] == pid)
    t = today()
    new = blank()
    new.update({"onboarded": True, "organ": p["organ"], "txDate": add_d(t, -p["tx"]), "name": "가상 환자 " + p["id"],
                "center": "OO대학병원 장기이식센터(예시)", "phone": "02-0000-0000", "records": vp_records(p, t),
                "demo": {"id": p["id"], "missed": p.get("missed", [])}})
    new["meds"] = [{"n": n, "t": tp, "times": list(ts)} for n, tp, ts in ORG[p["organ"]]["meds"]]
    st.session_state.S = new
    S2 = new
    for d in S2["records"]:
        for x in [{"key": f"{d}|{mi}|{tt}", "t": tt, "m": m} for mi, m in enumerate(S2["meds"]) for tt in m["times"]]:
            if d < t or not any(ms.startswith(x["t"]) and x["m"]["t"] == "면역억제제" for ms in p.get("missed", [])):
                S2["taken"][x["key"]] = True
    S2["labs"] = [{"k": "tac", "date": add_d(t, -62), "v": 7.8}, {"k": "tac", "date": add_d(t, -34), "v": 8.2}, {"k": "tac", "date": add_d(t, -6), "v": 6.9}]
    if p["organ"] == "kidney":
        S2["labs"] += [{"k": "cr", "date": add_d(t, -34), "v": 1.10}, {"k": "cr", "date": add_d(t, -6), "v": 1.12}]
    if p["organ"] == "liver":
        S2["labs"].append({"k": "afp", "date": add_d(t, -120), "v": 3.1})
    S2["lastCheck"] = {"bk": add_d(t, -12), "angio": add_d(t, -100), "afp": add_d(t, -120)}
    S2["nextLab"] = add_d(t, 2)


# ---------------- 공통 표시 ----------------
def verdict_box(e):
    bad = [x for x in e["items"] if RANK[x["lv"]] > 0]
    body = f"**{LV_ICON[e['lv']]} {LVT[e['lv']]}**\n\n{ACT[e['lv']]}"
    if bad:
        body += "\n\n" + "\n".join(f"- {x['name']}: {x['val']}" for x in bad)
    if e["lv"] == "er":
        body += "\n\n📞 **119**"
    elif e["lv"] == "call":
        body += f"\n\n📞 {S['center'] or '이식센터'} **{S['phone'] or '(더보기 › 내 정보에서 연락처 입력)'}**"
    {"er": st.error, "call": st.warning, "warn": st.warning, "ok": st.success}.get(e["lv"], st.info)(body)


def reason_table(e):
    if not e["items"]:
        return
    st.markdown("**판정 이유** · 가장 높은 단계가 최종 판정")
    df = pd.DataFrame([{"항목": x["name"], "내 값": x["val"], "기준": x["rule"], "판정": LV_ICON[x["lv"]] + " " + ("보류" if x["lv"] == "hold" else LVT[x["lv"]]),
                        "근거": src_text(x["src"])} for x in e["items"]])
    st.table(df.set_index("항목"))


def food_answer(q):
    q = (q or "").strip()
    if not q:
        return
    h = next((f for f in FOOD if any(w in q or q in w for w in f[0])), None)
    if h:
        {"er": st.error, "call": st.warning, "warn": st.warning}[h[1]](f"**{h[2]}**\n\n{h[3]}")
    else:
        st.info(f"'{q}'은(는) 목록에 없어요. 처음 먹는 음식·약은 이식센터에 확인해 주세요.")


# ---------------- 온보딩 ----------------
def onboarding():
    st.title("이식케어")
    st.caption("장기이식 환자 자기관리 · 교육용 프로토타입 · 판정은 진료를 대신하지 않습니다")
    st.subheader("1. 어떤 장기를 이식받으셨나요?")
    organ = st.radio("이식 장기", list(ORG), format_func=lambda k: ORG[k]["ko"] + "이식", horizontal=True, label_visibility="collapsed")
    st.caption({"kidney": "체중·소변량·혈압", "liver": "황달·변 색·간암 추적", "heart": "맥박·숨참·체중", "lung": "가정 폐활량(FEV1)"}[organ] + "을 중심으로 기록하고 판정해요.")
    st.subheader("2. 이식일과 이식센터")
    c1, c2 = st.columns(2)
    name = c1.text_input("이름 (앱에서 부를 이름)")
    tx = c2.date_input("이식일", value=datetime.fromisoformat(S["txDate"]).date(), max_value=now().date())
    c3, c4 = st.columns(2)
    center = c3.text_input("다니는 이식센터")
    phone = c4.text_input("이식센터 연락처 (코디네이터)")
    st.subheader("3. 복용 중인 약")
    st.caption(f"{ORG[organ]['ko']}이식에서 흔히 쓰는 약을 미리 넣었어요. 처방과 다르면 빼 주세요. 시간은 복약 탭에서 바꿀 수 있어요.")
    keep = []
    for n, tp, ts in ORG[organ]["meds"]:
        if st.checkbox(f"{n} ({tp}) · {', '.join(ts)}", value=True, key="ob_" + organ + n):
            keep.append({"n": n, "t": tp, "times": list(ts)})
    if st.button("시작하기", type="primary", width="stretch"):
        S.update({"onboarded": True, "organ": organ, "txDate": tx.isoformat(), "name": name.strip(), "center": center.strip(), "phone": phone.strip(), "meds": keep})
        st.rerun()
    st.divider()
    st.subheader("먼저 둘러보고 싶다면")
    st.caption("검증용 가상 환자의 2주 기록으로 바로 시작해요. 실제 사람 자료가 아니에요.")
    pid = st.selectbox("가상 환자", [p["id"] for p in VP], format_func=lambda i: f"{i} · " + next(p["desc"] for p in VP if p["id"] == i))
    if st.button("가상 환자로 체험하기", width="stretch"):
        load_vp(pid)
        st.rerun()
    st.divider()
    up = st.file_uploader("저장해 둔 내 기록 파일(.json)로 이어서 하기", type="json")
    if up:
        restore(up)


def restore(up):
    try:
        data = json.loads(up.getvalue().decode("utf-8"))
        assert "records" in data and "organ" in data
        st.session_state.S = {**blank(), **data}
        st.success("기록을 불러왔어요.")
        st.rerun()
    except Exception:
        st.error("이식케어에서 저장한 파일이 아니에요.")


# ---------------- 화면들 ----------------
def page_home():
    t, e, p = today(), eval_day(today()), phase()
    st.header(f"{S['name'] or '나'}의 오늘")
    st.caption(f"{ORG[S['organ']]['ko']}이식 · 이식 후 {day_no()}일째" + (f" · 가상 환자 {S['demo']['id']}" if S["demo"] else ""))
    for o in [o for o in S["orders"] if not o["ack"]]:
        st.warning(f"**이식센터 지시** · {o['at']}\n\n{o['text']}")
        if st.button("확인했어요", key="ack" + o["id"]):
            o["ack"] = now().strftime("%m/%d %H:%M")
            st.rerun()
    for m in [m for m in S["msgs"] if m.get("reply") and not m.get("seen")]:
        st.info(f"**센터 답변 도착** · {m['reply']}  \n(내 질문: {m['text']})")
    verdict_box(e)
    for lv, txt, src, _ in alerts():
        (st.warning if lv in ("call", "warn") else st.info)(f"{txt}  \n근거: {src_text(src)}")
    st.subheader("오늘 할 일")
    rec = t in S["records"]
    rd = now().weekday() in p[5]
    ds = doses(t)
    nxt = next((x for x in ds if not S["taken"].get(x["key"])), None)
    c1, c2, c3 = st.columns(3)
    c1.metric("기록", "완료" if rec else ("오늘 기록일" if rd else "쉬는 날"), help=p[4])
    c2.metric("복약", f"{sum(1 for x in ds if S['taken'].get(x['key']))}/{len(ds)}회", help=f"다음: {nxt['t']} {nxt['m']['n']}" if nxt else "오늘 약 모두 복용")
    nl = diff_d(t, S["nextLab"]) if S["nextLab"] else None
    c3.metric("혈중농도 검사", "날짜 입력 필요" if nl is None else ("지남" if nl < 0 else ("오늘" if nl == 0 else f"{nl}일 뒤")),
              help="검사 당일 아침 면역억제제는 채혈 후 복용")
    risk = next((r for r in GUIDE[S["organ"]]["risk"] if r[0] <= day_no() < r[1]), None)
    st.subheader(f"{p[2]} · {day_no()}일째")
    st.write(p[3])
    if risk:
        st.write(f"**{ORG[S['organ']]['ko']}이식 이 시기 주의:** {risk[2]} _({src_text(risk[3])})_")
    st.subheader("먹어도 될까요?")
    food_answer(st.text_input("음식·약 이름", placeholder="자몽, 진통제, 홍삼…", label_visibility="collapsed"))


def page_record():
    o, t = ORG[S["organ"]], today()
    st.header("기록")
    d = st.date_input("기록 날짜", value=now().date(), max_value=now().date()).isoformat()
    r = S["records"].get(d, {})
    with st.form("rec_form"):
        cols = st.columns(2)
        vals = {}
        for i, (k, label, unit, step) in enumerate(o["fields"]):
            b = baseline(S["records"], d, k, 5)
            vals[k] = cols[i % 2].number_input(f"{label} ({unit})", value=None if r.get(k) is None else float(r.get(k)), step=step, format="%.2f" if step < 0.1 else "%.1f" if step < 1 else "%.0f",
                                               placeholder=f"평소 {b:.1f}" if b is not None else "", key=f"f_{d}_{k}")
        st.markdown("**오늘 이런 증상이 있었나요?**")
        sx = {k: st.checkbox(label, value=bool(r.get(k)), key=f"s_{d}_{k}") for k, label, *_ in symptoms(S["organ"])}
        ok = st.form_submit_button("저장하고 해석 보기", type="primary", width="stretch")
    if ok:
        v = {k: (round(x) if k in ("urine", "sbp", "dbp", "hr") else x) for k, x in vals.items() if x is not None}
        v.update({k: True for k, x in sx.items() if x})
        if ("sbp" in v) != ("dbp" in v):
            st.error("혈압은 수축기·이완기를 함께 입력해 주세요.")
        elif not v:
            st.error("값을 하나 이상 입력해 주세요.")
        else:
            S["records"][d] = v
            st.rerun()
    if d in S["records"]:
        e = eval_day(d)
        verdict_box(e)
        reason_table(e)
        if st.button("이 날 기록 지우기"):
            del S["records"][d]
            st.rerun()
    st.subheader("추이")
    k = st.radio("항목", [f[0] for f in o["fields"]], format_func=lambda x: next(f[1] for f in o["fields"] if f[0] == x), horizontal=True, label_visibility="collapsed")
    ds = sorted(x for x in S["records"] if S["records"][x].get(k) is not None)[-14:]
    if len(ds) < 2:
        st.caption("기록이 2개 이상 쌓이면 그래프가 보여요.")
    else:
        df = pd.DataFrame({"날짜": pd.to_datetime(ds), "값": [S["records"][x][k] for x in ds]})
        n = 7 if k == "fev1" else 5
        b = baseline(S["records"], ds[-1], k, n)
        ch = alt.Chart(df).mark_line(point=True).encode(x=alt.X("날짜:T", axis=alt.Axis(format="%m/%d", title=None)),
                                                         y=alt.Y("값:Q", scale=alt.Scale(zero=False), title=None))
        if b is not None:
            ch = ch + alt.Chart(pd.DataFrame({"y": [b]})).mark_rule(strokeDash=[4, 4], color="#1f6f62").encode(y="y:Q")
        st.altair_chart(ch, width="stretch")
        st.caption(f"점선은 마지막 기록 직전 {n}회 평균({b:.2f})이에요." if b is not None else "앞선 기록이 3회 이상이면 평소 값(점선)이 그려져요.")
    st.subheader("최근 기록")
    rows = []
    for x in sorted(S["records"], reverse=True)[:10]:
        rows.append({"날짜": md(x), **{f[1]: S["records"][x].get(f[0]) for f in o["fields"][:3]}, "판정": LV_ICON[eval_day(x)["lv"]] + " " + LVT[eval_day(x)["lv"]]})
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def page_meds():
    t = today()
    st.header("복약")
    ds = doses(t)
    st.progress(sum(1 for x in ds if S["taken"].get(x["key"])) / len(ds) if ds else 0.0)
    for x in ds:
        late = not S["taken"].get(x["key"]) and x["t"] <= now_hm()
        c1, c2 = st.columns([3, 1])
        c1.markdown(f"`{x['t']}` **{x['m']['n']}** · {x['m']['t']}" + (" · :orange[시간이 지났어요]" if late else ""))
        on = c2.toggle("복용", value=bool(S["taken"].get(x["key"])), key="tk" + x["key"])
        if on != bool(S["taken"].get(x["key"])):
            S["taken"][x["key"]] = on
            if S["demo"]:
                S["demo"]["missed"] = None
            st.rerun()
    if missed(t):
        st.warning("면역억제제를 놓쳤다면 임의로 두 번 먹지 말고, 지금 먹어도 되는지 이식센터에 확인하세요.")
    st.subheader("최근 7일")
    week = [add_d(t, i - 6) for i in range(7)]
    ad = [adherence(d) for d in week]
    st.dataframe(pd.DataFrame([{md(d): ("-" if a is None else f"{round(a * 100)}%") for d, a in zip(week, ad)}]), hide_index=True, width="stretch")
    st.caption("복약 불이행 환자는 이식 장기를 잃을 위험이 약 7배 높았어요 (Butler 2004).")
    st.subheader("복용 중인 약")
    for i, m in enumerate(S["meds"]):
        c1, c2 = st.columns([4, 1])
        c1.write(f"**{m['n']}** · {m['t']} · {', '.join(m['times'])}")
        if c2.button("삭제", key=f"rm{i}"):
            S["meds"].pop(i)
            st.rerun()
    with st.form("addmed", clear_on_submit=True):
        c1, c2 = st.columns(2)
        n = c1.text_input("약 이름")
        tp = c2.selectbox("종류", ["면역억제제", "스테로이드", "동반 약물", "감염 예방"])
        c3, c4 = st.columns(2)
        t1 = c3.time_input("시간 1", value=datetime.strptime("09:00", "%H:%M").time())
        t2 = c4.text_input("시간 2 (선택, 예: 21:00)")
        if st.form_submit_button("약 추가"):
            if n.strip():
                S["meds"].append({"n": n.strip(), "t": tp, "times": [t1.strftime("%H:%M")] + ([t2.strip()] if t2.strip() else [])})
                st.rerun()


def page_labs():
    o, t = ORG[S["organ"]], today()
    st.header("검사")
    for lv, txt, src, _ in alerts():
        (st.warning if lv in ("call", "warn") else st.info)(f"{txt}  \n근거: {src_text(src)}")
    nl = st.date_input("다음 혈중농도 검사일", value=datetime.fromisoformat(S["nextLab"]).date() if S["nextLab"] else None)
    if nl and nl.isoformat() != S["nextLab"]:
        S["nextLab"] = nl.isoformat()
        st.rerun()
    st.caption("타크로리무스는 약 먹기 직전 농도(C0)로 용량을 정해요. 검사 당일 아침 약은 채혈을 마친 뒤 드세요. (KDIGO 2009)")
    with st.form("lab", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        k = c1.selectbox("항목", [x[0] for x in o["labs"]], format_func=lambda x: next(l[1] for l in o["labs"] if l[0] == x))
        d = c2.date_input("검사일", value=now().date(), max_value=now().date())
        v = c3.number_input("결과 값", value=None, step=0.01)
        if st.form_submit_button("저장하고 지난 결과와 비교") and v is not None:
            S["labs"].append({"k": k, "date": d.isoformat(), "v": v})
            if k == "afp":
                S["lastCheck"]["afp"] = d.isoformat()
            st.rerun()
    c1, c2 = st.columns(2)
    a = c1.number_input("타크로리무스 목표 최저 (ng/mL)", value=float(S["target"][0]), step=0.5)
    b = c2.number_input("타크로리무스 목표 최고 (ng/mL)", value=float(S["target"][1]), step=0.5)
    if b > a > 0 and [a, b] != S["target"]:
        S["target"] = [a, b]
        st.rerun()
    cd = check_due(S["organ"], S["lastCheck"], day_no(), t)
    if cd:
        st.subheader(f"{o['ko']}이식 정기검사")
        for c in cd:
            v = st.date_input(f"{c['name']} 마지막 검사일 · 권고 주기 {c['every']}일 ({src_text(c['src'])})",
                              value=datetime.fromisoformat(c["last"]).date() if c["last"] else None, max_value=now().date(), key="chk" + c["k"])
            if v and v.isoformat() != c["last"]:
                S["lastCheck"][c["k"]] = v.isoformat()
                st.rerun()
    for k, n, u in o["labs"]:
        L = sorted([l for l in S["labs"] if l["k"] == k], key=lambda x: x["date"])[-6:]
        st.markdown(f"**{n}** ({u})" + (f" · 목표 {S['target'][0]}~{S['target'][1]}" if k == "tac" else ""))
        if L:
            st.dataframe(pd.DataFrame([{"날짜": l["date"], "값": l["v"], "변화": "" if i == 0 or not L[i - 1]["v"] else f"{(l['v'] - L[i - 1]['v']) / L[i - 1]['v'] * 100:+.0f}%"}
                                       for i, l in enumerate(L)]), hide_index=True, width="stretch")
        else:
            st.caption("아직 결과가 없어요.")


def page_guide():
    o, G, d = S["organ"], GUIDE[S["organ"]], day_no()
    st.header(f"{ORG[o]['ko']}이식 가이드")
    st.subheader("이런 점이 달라요")
    for h, body, src in G["feat"]:
        st.markdown(f"**{h}**  \n{body}  \n_근거: {src_text(src)}_")
    st.subheader("시기별로 조심할 것")
    for a, b, txt, src in G["risk"]:
        label = "첫 1개월" if a == 0 else (f"{a // 30}개월 이후" if b >= 10 ** 9 else f"{a // 30}~{b // 30}개월")
        st.markdown(("👉 " if a <= d < b else "") + f"**{label}** · {txt} _({src_text(src)})_")
    st.subheader("이럴 땐 이렇게")
    st.dataframe(pd.DataFrame([{"증상": x[1], "할 일": LV_ICON[x[2]] + " " + LVT[x[2]], "이유": x[3], "근거": src_text(x[4])} for x in SX.get(o, []) + SX["common"]]),
                 hide_index=True, width="stretch")
    st.subheader("정기검사")
    for n, every, src in G["checks"]:
        st.markdown(f"- **{n}** · {every} _({src_text(src)})_")
    st.subheader("시기별 안내")
    for a, b, title, body, freq, _ in PHASES:
        st.markdown(("👉 " if a <= d < b else "") + f"**{title}** · {body} _(기록: {freq})_")
    st.caption("기록 빈도는 임상 기준이 아니라 일정이라 센터가 정해요(앱 기본값은 예시).")
    with st.expander("이식환자 10계명 (국내 이식센터 환자교육자료)"):
        for i, r in enumerate(RULES10, 1):
            st.write(f"{i}. {r}")


def page_ask():
    st.header("센터에 질문 보내기")
    e = eval_day(today())
    for m in S["msgs"]:
        if m.get("reply"):
            m["seen"] = True
    st.caption("오늘 기록과 판정이 함께 전달돼서 코디네이터가 다시 묻지 않아도 돼요. 급한 증상은 전화하세요.")
    with st.form("ask", clear_on_submit=True):
        kind = st.selectbox("질문 종류", ["약 (용량·시간·바뀐 약)", "증상", "검사 일정·결과", "생활 (음식·운동·여행)", "기타"])
        txt = st.text_area("질문 내용", placeholder="예: 약국에서 받은 타크로리무스 모양이 달라졌어요. 같은 약인가요?")
        st.caption(f"함께 보낼 정보: 오늘 판정 '{LVT[e['lv']]}'" + "".join(" · " + x["name"] for x in e["items"] if RANK[x["lv"]] > 0))
        if st.form_submit_button("보내기", type="primary") and txt.strip():
            S["msgs"].append({"id": str(now().timestamp()), "kind": kind, "text": txt.strip(), "at": now().strftime("%m/%d %H:%M"), "lv": e["lv"],
                              "ctx": [x["name"] + " " + x["val"] for x in e["items"] if RANK[x["lv"]] > 0], "reply": None, "seen": False})
            st.success("보냈어요. 이식센터 화면에서 확인할 수 있어요.")
    st.subheader("보낸 질문")
    for m in reversed(S["msgs"]):
        st.markdown(f"**{m['kind']} · {m['at']}**  \n{m['text']}  \n" + (f":green[센터 답변: {m['reply']}]" if m.get("reply") else "_답변 기다리는 중_"))


def page_summary():
    st.header("외래 전 한 장 요약")
    o, t = ORG[S["organ"]], today()
    e = eval_day(t)
    wk = [add_d(t, i - 13) for i in range(14)]
    ad = [a for a in (adherence(d) for d in wk) if a is not None]
    L = [f"[외래 전 요약] {S['name'] or '환자'} · {o['ko']}이식 · 이식 후 {day_no()}일", f"작성일 {t}", "", f"■ 오늘 판정: {LVT[e['lv']]}"]
    L += [f"  - {x['name']}: {x['val']}" for x in e["items"] if RANK[x["lv"]] > 0]
    L += ["", "■ 최근 수치 (평소 → 최근)"]
    for k, label, unit, _ in o["fields"]:
        ds = sorted(x for x in S["records"] if S["records"][x].get(k) is not None)
        b = baseline(S["records"], ds[-1], k, 5) if ds else None
        L.append(f"  {label}: {'-' if b is None else round(b, 2)} → {S['records'][ds[-1]][k] if ds else '-'} {unit}")
    sy = [f"{md(d)} {lab}" for d in sorted(S["records"]) if d in wk for k, lab, *_ in symptoms(S["organ"]) if S["records"][d].get(k)]
    L += ["", f"■ 2주간 증상: {', '.join(sy) or '없음'}", f"■ 2주 복약률: {round(avg(ad) * 100)}%" if ad else "■ 2주 복약률: -", "", "■ 최근 검사"]
    for k, n, u in o["labs"]:
        x = sorted([l for l in S["labs"] if l["k"] == k], key=lambda y: y["date"])[-3:]
        if x:
            L.append(f"  {n}: " + " → ".join(f"{l['v']}({md(l['date'])})" for l in x) + f" {u}")
    L += ["", "■ 진료 때 물어볼 것: "]
    st.code("\n".join(L), language=None)
    st.caption("오른쪽 위 복사 버튼으로 복사해 진료실에서 보여 주세요.")


def page_basis():
    o = S["organ"]
    T, K, H, Lg = CFG["temp"], CFG["kidney"], CFG["heart"], CFG["lung"]
    st.header(f"판정 근거 ({ORG[o]['ko']}이식)")
    st.caption("판정은 생성형 AI가 아니라 아래 규칙으로 계산해요. 같은 기록이면 항상 같은 결과가 나와요.")
    rows = [("공통", "체온", f"{T['er']}℃↑ 응급실 · {T['call']}℃↑ 연락", "국내 센터 10계명 · Cleveland Clinic · OHSU"), ("공통", "면역억제제 체크 누락", "주의", "Butler 2004 · Pinsky 2009")]
    if o == "kidney":
        rows += [("신장", "체중", f"하루 +{K['w1Call']}kg · 2일 연속 +{K['w2Each']} · 7일 +{K['w7Call']} → 연락", "Johns Hopkins · UC Davis · Dartmouth"),
                 ("신장", "혈압", f"{K['sbpCall']}/{K['dbpCall']}↑ 연락 · {K['sbpWarn']}/{K['dbpWarn']}↑ 주의", "KDIGO 2021 · Emory")]
    if o == "heart":
        rows += [("심장", "안정 시 맥박", f"{H['hrLow']} 미만·{H['hrHigh']} 초과 → 연락 (90~110은 흔함)", "Cleveland Clinic · URMC · OpenAnesthesia"),
                 ("심장", "체중", f"3일 연속 하루 +{H['w3Each']}kg 또는 7일 +{H['w7Call']}kg → 연락", "URMC"),
                 ("심장", "혈압", f"{H['sbpCall']}/{H['dbpCall']} 초과·수축기 {H['sbpLow']} 미만 → 연락", "Cleveland Clinic")]
    if o == "lung":
        rows.append(("폐", "가정 FEV1", f"기준선(앞선 7회 평균) 대비 {int(Lg['fevCall'] * 100)}%↓ → 연락", "UW Medicine · Bjortuft 1993 · ISHLT"))
    for x in symptoms(o):
        rows.append(("공통" if x in SX["common"] else ORG[o]["ko"], x[1], LVT[x[2]], src_text(x[4])))
    rows += [("검사", "타크로리무스 C0", "센터 목표 범위 밖 → 연락", "KDIGO 2009 · FDA 허가사항"),
             ("검사", "타크로리무스 변동(최근 3~5회 표준편차)", f"{CFG['lab']['mlvi']} 이상 → 주의", "Christina 2014")]
    if o == "kidney":
        rows.append(("검사", "크레아티닌", f"직전 {CFG['lab']['crN']}회 평균보다 {int(CFG['lab']['crRise'] * 100)}%↑ → 연락", "KDIGO 2009 · 이식 임상시험 기준"))
    for c in check_due(o, S["lastCheck"], day_no(), today()):
        rows.append(("정기검사", c["name"], f"{c['every']}일마다", src_text(c["src"])))
    st.dataframe(pd.DataFrame(rows, columns=["구분", "항목", "기준", "근거"]), hide_index=True, width="stretch")
    st.markdown("""**판정 원칙**
- 항목별 단계 중 가장 높은 단계가 최종 판정
- FEV1은 내 앞선 기록 평균(기준선)과 비교. 최근 14일 안에 3회 미만이면 '판정 보류'
- 문헌에 수치 기준이 없는 항목(소변량 %, 평소 대비 맥박 등)은 앱이 값을 정하지 않음. 센터가 이식센터 화면에서 값을 넣으면 그때부터 판정
- 결과는 진단이 아니라 '언제 누구에게 연락할지'에 대한 안내""")


def page_verify():
    st.header("특수 상황 검증")
    res = run_validation(today())
    n = sum(1 for *_, ok in res if ok)
    st.metric("기대 결과와 일치", f"{n}/{len(res)}")
    st.caption("규칙이 틀리기 쉬운 상황만 골랐어요. 기대 결과를 먼저 정하고, 지금 앱의 판정 코드를 실제로 돌려 비교해요. 실제 사람 자료가 아니에요.")
    st.dataframe(pd.DataFrame([{"환자": f"{p['id']} · {ORG[p['organ']]['ko']}", "상황": p["desc"], "확인하려는 것": p["why"],
                                "기대": LV_ICON[p["expect"]] + " " + LVT[p["expect"]], "앱 결과": LV_ICON[e["lv"]] + " " + LVT[e["lv"]], "일치": "✓" if ok else "✕"}
                               for p, e, ok in res]), hide_index=True, width="stretch")
    st.caption("'코드가 기준대로 계산한다'를 보여 줄 뿐, '실제 거부반응을 잘 맞힌다'를 보여 주지는 않아요.")
    pid = st.selectbox("이 상황으로 앱 열어 보기", [p["id"] for p in VP], format_func=lambda i: f"{i} · " + next(p["desc"] for p in VP if p["id"] == i))
    if st.button("이 환자로 열기"):
        load_vp(pid)
        st.rerun()


def page_data():
    st.header("기록 관리")
    st.info("이 앱은 서버에 기록을 저장하지 않아요. 창을 닫으면 사라지니, 아래에서 내 기록 파일을 내려받아 두었다가 다음에 불러오세요.")
    st.download_button("내 기록 파일 저장 (.json, 다음에 이어서 하기)", json.dumps(S, ensure_ascii=False, indent=1), file_name=f"이식케어_{today()}.json",
                       mime="application/json", width="stretch")
    up = st.file_uploader("저장해 둔 기록 파일 불러오기", type="json")
    if up:
        restore(up)
    keys = ["weight", "urine", "sbp", "dbp", "hr", "fev1", "temp"]
    allsx = sorted({x[0] for v in SX.values() for x in v})
    rows = [{"date": d, **{k: S["records"][d].get(k, "") for k in keys}, "symptoms": ";".join(s for s in allsx if S["records"][d].get(s))} for d in sorted(S["records"])]
    st.download_button("측정 기록만 CSV로 내보내기", pd.DataFrame(rows, columns=["date"] + keys + ["symptoms"]).to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"이식케어_기록_{today()}.csv", mime="text/csv", width="stretch")
    st.subheader("내 정보")
    c1, c2 = st.columns(2)
    S["name"] = c1.text_input("이름", S["name"])
    S["txDate"] = c2.date_input("이식일", value=datetime.fromisoformat(S["txDate"]).date(), max_value=now().date()).isoformat()
    c3, c4 = st.columns(2)
    S["center"] = c3.text_input("이식센터", S["center"])
    S["phone"] = c4.text_input("연락처", S["phone"])
    st.subheader("처음부터 다시 설정")
    if st.checkbox("모든 기록과 설정을 지우는 데 동의합니다"):
        if st.button("모두 지우기", type="primary"):
            st.session_state.S = blank()
            st.rerun()


# ---------------- 이식센터(코디네이터) 화면 ----------------
OTHERS = [
    {"n": "정OO", "organ": "kidney", "day": 64, "lv": "er", "why": ["체온 38.6℃"], "adh": 100, "lastRec": 0, "tac": [9.5, 10.2, 9.8], "tg": [8, 12]},
    {"n": "이OO", "organ": "lung", "day": 420, "lv": "call", "why": ["가정 FEV1 기준선 대비 −12%"], "adh": 92, "lastRec": 0, "tac": [9.1, 8.4, 8.8], "tg": [8, 12]},
    {"n": "한OO", "organ": "kidney", "day": 1290, "lv": "ok", "why": [], "adh": 95, "lastRec": 1, "tac": [6.2, 5.9, 4.1], "tg": [5, 8], "cr": [1.20, 1.25, 1.22, 1.60]},
    {"n": "박OO", "organ": "liver", "day": 1500, "lv": "ok", "why": [], "adh": 71, "lastRec": 9, "tac": [3.1, 7.9, 4.2, 8.8], "tg": [4, 8]},
    {"n": "최OO", "organ": "heart", "day": 410, "lv": "ok", "why": [], "adh": 100, "lastRec": 0, "tac": [10.1, 9.8, 10.4], "tg": [8, 12], "overdue": "관상동맥 혈관 검사 기록 없음 · 권고 365일"},
    {"n": "윤OO", "organ": "kidney", "day": 200, "lv": "ok", "why": [], "adh": 98, "lastRec": 0, "tac": [7.0, 7.5, 7.2], "tg": [6, 10],
     "q": "[약 (용량·시간·바뀐 약)] 약국에서 받은 타크로리무스 캡슐 색이 달라졌어요. 같은 약인가요?"},
]
QTAB = [("now", "증상·수치", "원격 모니터링 경보의 58%가 FEV1 저하 등 수치 변화였어요 (Mayo 2026). 판정 이유와 함께 위험 순으로 보여 줘요."),
        ("lab", "검사 후속", "결과를 본 뒤 용량 지시·재검 예약이 코디네이터 몫이에요. 농도 변동이 크면 복약 문제를 의심해요 (Christina 2014)."),
        ("drop", "기록 끊김·복약", "국내 복약 앱 RCT에서 중도 이탈이 컸어요 (Han 2019). 오래 기록 안 한 순으로 보여 줘요(컷오프는 센터 설정)."),
        ("ask", "환자 질문", "코디네이터 전화의 46%가 일반 질문이었고 (Watts 1995), 면역억제제 혼란 전화를 하루 3건 이상 받는 코디네이터가 44%였어요 (Zagadailov 2013).")]
ACTN = {"er": "119·응급실 안내 여부 확인 → 담당의 즉시 보고", "call": "환자에게 전화해 증상 재확인 → 담당의 보고, 외래·검사 앞당기기",
        "tac": "복용·채혈 시간(C0) 확인 → 담당의 용량 지시 → 앱으로 지시 전송 후 환자 확인 받기", "mlvi": "복약 상담: 빠뜨린 날, 복용 시간, 약 변경(제네릭) 여부 확인",
        "cr": "재검 예약, 담당의 보고", "due": "검사 예약 안내", "drop": "전화로 이유 확인 (불편·기기·증상 없음 등)", "adh": "복약 상담, 알림 시간 조정",
        "ask": "답변 작성 (필요하면 담당의·약제부 확인)"}


def drop_items(lr, ad):
    C, a = S["cfg"], []
    if (lr >= C["dropDays"]) if C.get("dropDays") is not None else lr >= 1:
        a.append(("drop", "warn", "기록 없음" if lr >= 99 else f"{lr}일째 기록 없음" + (f" · 7일 복약률 {ad}%" if ad is not None else ""), "drop", None))
    if C.get("adhMin") is not None and ad is not None and ad < C["adhMin"]:
        a.append(("drop", "warn", f"7일 복약률 {ad}%", "adh", None))
    return a


def center_items():
    P = []
    for o in OTHERS:
        it = []
        if RANK[o["lv"]] > 0:
            it.append(("now", o["lv"], ", ".join(o["why"]), o["lv"], None))
        lt = o["tac"][-1]
        if lt < o["tg"][0] or lt > o["tg"][1]:
            it.append(("lab", "call", f"타크로리무스 {lt} (목표 {o['tg'][0]}~{o['tg'][1]})", "tac", None))
        if len(o["tac"]) >= 3 and sd(o["tac"]) >= CFG["lab"]["mlvi"]:
            it.append(("lab", "warn", f"농도 변동(표준편차) {sd(o['tac']):.1f}", "mlvi", None))
        if o.get("cr"):
            n, b = o["cr"][-1], avg(o["cr"][-4:-1])
            if (n - b) / b >= CFG["lab"]["crRise"]:
                it.append(("lab", "call", f"크레아티닌 {n} (직전 3회 평균 {b:.2f}, +{round((n - b) / b * 100)}%)", "cr", None))
        if o.get("overdue"):
            it.append(("lab", "warn", o["overdue"], "due", None))
        it += drop_items(o["lastRec"], o["adh"])
        if o.get("q"):
            it.append(("ask", "warn", o["q"], "ask", None))
        P.append({"id": "ex:" + o["n"], "name": o["n"], "organ": o["organ"], "day": o["day"], "adh": o["adh"], "lastRec": o["lastRec"], "tac": o["tac"], "tg": o["tg"], "me": False, "items": it})
    if S["onboarded"]:
        t, e, it = today(), eval_day(today()), []
        if RANK[e["lv"]] > 0:
            it.append(("now", e["lv"], ", ".join(x["name"] + " " + x["val"] for x in e["items"] if RANK[x["lv"]] > 0), e["lv"], None))
        for lv, txt, src, kind in alerts():
            it.append(("lab", lv, txt.split(" — ")[0], kind, None))
        ks = sorted(S["records"])
        lr = diff_d(ks[-1], t) if ks else 99
        wk = [a for a in (adherence(add_d(t, i - 6)) for i in range(7)) if a is not None]
        ad = round(avg(wk) * 100) if wk else None
        it += drop_items(lr, ad)
        for m in S["msgs"]:
            if not m.get("reply"):
                it.append(("ask", m["lv"] if RANK.get(m["lv"], 0) > 0 else "warn", f"[{m['kind']}] {m['text']}" + (f" · 앱 판정: {', '.join(m['ctx'])}" if m["ctx"] else ""), "ask", m["id"]))
        tac = [l["v"] for l in sorted([l for l in S["labs"] if l["k"] == "tac"], key=lambda x: x["date"])]
        P.insert(0, {"id": "me", "name": (S["name"] or "나")[:8], "organ": S["organ"], "day": day_no(), "adh": ad if ad is not None else "-", "lastRec": lr, "tac": tac,
                     "tg": S["target"], "me": True, "items": it})
    done = {l["key"] for l in S["log"]}
    for p in P:
        p["items"] = [{"tab": x[0], "lv": x[1], "text": x[2], "act": x[3], "mid": x[4], "key": f"{p['id']}|{x[3]}|{x[4] or x[2]}"} for x in p["items"]]
        for i in p["items"]:
            i["done"] = i["key"] in done
    return P


def log_it(key, name, what, note=""):
    S["log"].append({"key": key, "name": name, "what": what, "note": note, "at": now().strftime("%m/%d %H:%M"), "day": today()})


def chart_note(p):
    L = [f"[앱 기록 요약] {p['name']} · {ORG[p['organ']]['ko']}이식 {p['day']}일째 · {today()}"]
    if p["me"]:
        e = eval_day(today())
        L.append(f"오늘 앱 판정: {LVT[e['lv']]}")
        L += [f"- {x['name']}: {x['val']} (기준: {x['rule']})" for x in e["items"] if RANK[x["lv"]] > 0]
    else:
        L += [f"- {i['text']}" for i in p["items"] if i["tab"] == "now"]
    L.append(f"7일 복약률: {p['adh']}{'' if p['adh'] == '-' else '%'} · 마지막 기록: {'없음' if p['lastRec'] >= 99 else str(p['lastRec']) + '일 전'}")
    if p["tac"]:
        L.append(f"타크로리무스: {' → '.join(map(str, p['tac'][-5:]))} (목표 {p['tg'][0]}~{p['tg'][1]})" + (f" · 변동 SD {sd(p['tac'][-5:]):.1f}" if len(p["tac"]) >= 3 else ""))
    L += [f"처리: {l['at']} {l['what']}" + (f" — {l['note']}" if l["note"] else "") for l in S["log"] if l["key"].startswith(p["id"] + "|")]
    return "\n".join(L)


def page_center():
    st.header("코디네이터 처리 대기열")
    P = center_items()
    opn = [(p, i) for p in P for i in p["items"] if not i["done"]]
    c = st.columns(4)
    c[0].metric("처리 대기", len(opn))
    c[1].metric("증상·수치", sum(1 for _, i in opn if i["tab"] == "now"))
    c[2].metric("환자 질문", sum(1 for _, i in opn if i["tab"] == "ask"))
    c[3].metric("오늘 처리함", sum(1 for l in S["log"] if l["day"] == today()))
    tabs = st.tabs([f"{q[1]} {sum(1 for _, i in opn if i['tab'] == q[0])}" for q in QTAB])
    for tab, (code, label, why) in zip(tabs, QTAB):
        with tab:
            st.caption("왜 필요한가: " + why)
            lst = sorted([(p, i) for p, i in opn if i["tab"] == code], key=lambda x: (-RANK[x[1]["lv"]], -x[0]["lastRec"] if code == "drop" else 0))
            if not lst:
                st.caption("대기 중인 항목이 없어요.")
            for p, i in lst:
                with st.container(border=True):
                    st.markdown(f"{LV_ICON[i['lv']]} **{p['name']}** · {ORG[p['organ']]['ko']} {p['day']}일 · {'🔵 앱 기록 중' if p['me'] else '예시'}  \n{i['text']}  \n"
                                f"_표준 처리: {ACTN[i['act']]}_")
                    if i["act"] == "ask" and p["me"]:
                        rep = st.text_input("답변", key="rep" + i["key"])
                        if st.button("답변 보내기", key="rb" + i["key"]) and rep.strip():
                            m = next(m for m in S["msgs"] if m["id"] == i["mid"])
                            m["reply"], m["seen"] = rep.strip(), False
                            log_it(i["key"], p["name"], "질문에 답변", rep.strip())
                            st.rerun()
                    if i["act"] == "tac" and p["me"]:
                        od = st.text_input("용량 지시", placeholder="예: 저녁 타크로리무스 1mg→0.5mg", key="od" + i["key"])
                        if st.button("지시 보내기", key="ob" + i["key"]) and od.strip():
                            S["orders"].append({"id": str(now().timestamp()), "text": od.strip(), "at": now().strftime("%m/%d %H:%M"), "ack": None})
                            log_it(i["key"], p["name"], "용량 지시 전송", od.strip())
                            st.rerun()
                    if st.button("처리 완료", key="dn" + i["key"]):
                        log_it(i["key"], p["name"], ACTN[i["act"]].split(" → ")[0])
                        st.rerun()
    st.subheader("환자별 차트용 요약")
    pid = st.selectbox("환자", [p["id"] for p in P], format_func=lambda x: next(p["name"] + (" (앱 기록 중)" if p["me"] else " (예시)") for p in P if p["id"] == x))
    sel = next(p for p in P if p["id"] == pid)
    st.code(chart_note(sel), language=None)
    if sel["me"]:
        with st.form("order", clear_on_submit=True):
            od = st.text_input("이 환자에게 지시 보내기", placeholder="예: 다음 주 화요일 채혈 전 아침 약 거르기")
            if st.form_submit_button("지시 보내기") and od.strip():
                S["orders"].append({"id": str(now().timestamp()), "text": od.strip(), "at": now().strftime("%m/%d %H:%M"), "ack": None})
                log_it("me|order|" + od.strip(), sel["name"], "지시 전송", od.strip())
                st.rerun()
        if S["orders"]:
            st.caption("보낸 지시: " + " · ".join(f"{o['text']} ({'환자 확인 ' + o['ack'] if o['ack'] else '미확인'})" for o in S["orders"]))
    st.subheader("센터 설정값")
    st.caption("문헌에 수치 기준이 없는 항목은 센터가 정해요. 0이나 빈칸이면 앱은 기록만 하고 판정하지 않아요.")
    cols = st.columns(2)
    for n, (k, label, unit, organ) in enumerate(CENTER_KEYS):
        v = cols[n % 2].number_input(label + ("" if organ == "all" else f" ({ORG[organ]['ko']})"), value=S["cfg"].get(k), step=1.0, key="cfg" + k)
        if (v or None) != S["cfg"].get(k):
            if v:
                S["cfg"][k] = v
            else:
                S["cfg"].pop(k, None)
            st.rerun()
    st.subheader("처리 기록")
    if S["log"]:
        st.dataframe(pd.DataFrame([{"시각": l["at"], "환자": l["name"], "처리": l["what"], "메모": l["note"]} for l in reversed(S["log"][-10:])]), hide_index=True, width="stretch")
    else:
        st.caption("처리 완료를 누르면 누가 언제 무엇을 했는지 남아요.")
    st.caption("🔵 표시는 이 앱에서 기록 중인 환자예요. 답변·지시는 환자 화면에 바로 보여요. 나머지는 예시이고, 실제 운영에는 환자 동의를 받은 센터 연결이 필요해요.")


# ---------------- 라우팅 ----------------
if not S["onboarded"]:
    view = st.sidebar.radio("화면", ["환자 앱", "이식센터 화면"])
    if view == "환자 앱":
        onboarding()
    else:
        page_center()
else:
    nt = len([o for o in S["orders"] if not o["ack"]]) + len([m for m in S["msgs"] if m.get("reply") and not m.get("seen")])
    pages = {"홈": page_home, "기록": page_record, "복약": page_meds, "검사": page_labs, f"{ORG[S['organ']]['ko']}이식 가이드": page_guide,
             "센터에 질문": page_ask, "외래 전 요약": page_summary, "판정 근거": page_basis, "특수 상황 검증": page_verify, "기록 관리·내 정보": page_data,
             "─ 이식센터 화면 (코디네이터)": page_center}
    st.sidebar.title("이식케어")
    st.sidebar.caption(f"{S['name'] or '나'} · {ORG[S['organ']]['ko']}이식 {day_no()}일째")
    if nt:
        st.sidebar.warning(f"🔔 센터 지시·답변 {nt}건 · 홈에서 확인")
    choice = st.sidebar.radio("화면", list(pages), label_visibility="collapsed")
    st.sidebar.caption("교육용 프로토타입 · 판정은 진료를 대신하지 않습니다. 기록은 서버에 저장되지 않으니 '기록 관리'에서 파일로 저장하세요.")
    pages[choice]()
