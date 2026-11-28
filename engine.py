"""이식케어 판정 엔진 (규칙 기반, 생성형 AI 사용 안 함).

같은 입력이면 항상 같은 결과가 나온다. 기준값은 아래 CFG 한곳에 모아 두었고,
대괄호 번호는 '이식케어 설계 근거' 문서의 참고문헌 번호다.
문헌 근거가 없는 값은 여기서 정하지 않고, 센터가 center 설정으로 넣을 때만 판정한다.
"""
from datetime import date, timedelta
import math

CFG = {
    "temp": {"call": 38.0, "er": 38.3},
    "kidney": {"w1Call": 1.4, "w2Each": 0.9, "w7Call": 1.8, "sbpWarn": 130, "dbpWarn": 80, "sbpCall": 170, "dbpCall": 100},
    "heart": {"hrLow": 60, "hrHigh": 120, "w3Each": 0.45, "w7Call": 2.3, "sbpCall": 140, "dbpCall": 90, "sbpLow": 90},
    "lung": {"fevCall": 0.10},
    "lab": {"crRise": 0.25, "crN": 3, "mlvi": 2.0},
    "base": {"min": 3, "days": 14},
}

# 센터가 정하는 값 (기본값 없음)
CENTER_KEYS = [
    ("urineRatio", "소변량: 평소 대비 몇 % 이하면 연락", "%", "kidney"),
    ("hrRise", "맥박: 평소보다 몇 회 이상 빠르면 주의", "회", "heart"),
    ("fevWarn", "FEV1: 기준선 대비 몇 % 떨어지면 주의 (10% 미만 값)", "%", "lung"),
    ("dropDays", "대기열: 며칠 무기록이면 표시", "일", "all"),
    ("adhMin", "대기열: 7일 복약률 몇 % 미만이면 표시", "%", "all"),
]

RANK = {"none": -2, "hold": -1, "ok": 0, "warn": 1, "call": 2, "er": 3}
LVT = {"none": "아직 기록 전", "hold": "판정 보류", "ok": "평소 범위", "warn": "주의", "call": "오늘 이식센터 연락", "er": "지금 응급실"}
ACT = {
    "none": "오늘 기록을 남기면 평소 값과 비교해 알려 드려요.",
    "hold": "비교할 앞선 기록이 부족해 일부 항목을 판정하지 않았어요. 며칠 더 기록하면 평소 값과 비교해 드려요.",
    "ok": "평소 범위 안이에요. 다음 기록일에 같은 시간에 재 주세요.",
    "warn": "지켜볼 변화가 있어요. 안내대로 다시 재고, 계속되면 이식센터에 알려 주세요.",
    "call": "다음 외래까지 기다리지 말고 오늘 이식센터에 전화해 아래 내용을 알려 주세요.",
    "er": "지금 응급실에 가세요. '장기이식 환자, 면역억제제 복용 중'이라고 먼저 알려 주세요.",
}

# 증상: (키, 이름, 단계, 이유, 근거)
SX = {
    "common": [
        ("diarrhea", "설사·구토", "call", "설사 중 면역억제제 농도 상승", "[22]"),
        ("emerg", "흉통·실신·심한 호흡곤란", "er", "응급 상황 목록", "[25]"),
        ("thirst", "심한 갈증·소변이 잦음", "warn", "이식 후 당뇨 신호 (10~40%에서 발생)", "[38]"),
        ("skin", "낫지 않는 상처·새로 생기거나 변하는 점", "warn", "면역억제제로 피부암 위험 증가", "[37]"),
    ],
    "kidney": [
        ("pain", "이식 부위 통증·압통", "call", "거부반응 신호", "[10][11]"),
        ("dysuria", "소변 볼 때 타는 느낌", "call", "감염 신호", "[11]"),
        ("oliguria", "소변량이 평소보다 눈에 띄게 줄었음", "call", "거부반응 의심 기준 (설명 안 되는 소변량 감소)", "[10][11][40]"),
        ("hematuria", "소변이 붉음(혈뇨)", "call", "BK 바이러스·거부반응 의심 시 조직검사 기준", "[35]"),
    ],
    "liver": [
        ("jaundice", "눈·피부가 노래짐", "call", "간이식 거부반응·담도 합병증 신호", "[16][33]"),
        ("dark", "진한 소변·흰 변", "call", "간이식 거부반응·담도 합병증 신호", "[16][33]"),
        ("ruq", "오른쪽 윗배 통증", "call", "담도 합병증 신호 (간이식 후 가장 흔한 합병증)", "[33]"),
        ("itch", "심한 가려움", "warn", "간이식 거부반응 신호", "[16]"),
        ("edema", "부종", "warn", "간이식 거부반응 신호", "[16]"),
    ],
    "heart": [
        ("dyspnea", "평소보다 숨참", "call", "심장이식 거부반응 신호", "[13][27]"),
        ("exert", "움직일 때 숨참·심한 피로 (가슴 통증 없어도)", "call", "이식 심장은 신경이 끊겨 혈관병(CAV)이 흉통 없이 올 수 있음", "[30]"),
        ("edema", "다리 부종", "warn", "심장이식 거부반응 신호", "[27]"),
    ],
    "lung": [
        ("cough", "기침·가래 증가", "call", "폐이식 연락 기준", "[15]"),
        ("dyspnea", "평소보다 숨참", "call", "폐이식 연락 기준", "[15]"),
        ("reflux", "신물·역류·식후 기침", "warn", "역류·흡인이 만성 거부반응 위험과 연관", "[32]"),
    ],
}


def symptoms(organ):
    return SX["common"] + SX.get(organ, [])


def iso(d):
    return d.isoformat()


def add_d(s, n):
    return iso(date.fromisoformat(s) + timedelta(days=n))


def diff_d(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def avg(a):
    return sum(a) / len(a)


def sd(a):
    m = avg(a)
    return math.sqrt(sum((x - m) ** 2 for x in a) / (len(a) - 1))


def sg(v, dp=1):
    return "-" if v is None else (f"+{v:.{dp}f}" if v >= 0 else f"{v:.{dp}f}")


def r1(v):
    return round(v * 10) / 10


def prev_vals(R, d, k, n):
    out = []
    for i in range(1, CFG["base"]["days"] + 1):
        if len(out) >= n:
            break
        r = R.get(add_d(d, -i))
        if r and r.get(k) is not None:
            out.append(r[k])
    return out


def baseline(R, d, k, n):
    p = prev_vals(R, d, k, n)
    return avg(p) if len(p) >= CFG["base"]["min"] else None


def at(R, d, off, k):
    r = R.get(add_d(d, off))
    return r.get(k) if r else None


def near7(R, d, k):
    for off in (-7, -6, -8):
        v = at(R, d, off, k)
        if v is not None:
            return v
    return None


def evaluate(organ, R, d, missed=None, center=None):
    """하루 기록을 판정한다. 반환: {'lv': 단계, 'items': [{name,val,rule,lv,src}]}"""
    r = R.get(d)
    if not r:
        return {"lv": "none", "items": []}
    CC = center or {}
    it = []

    def add(name, val, rule, lv, src):
        it.append({"name": name, "val": val, "rule": rule, "lv": lv, "src": src})

    if r.get("temp") is not None:
        t, T = r["temp"], CFG["temp"]
        add("체온", f"{t}℃", f"{T['er']}↑ 응급실 · {T['call']}↑ 연락",
            "er" if t >= T["er"] else "call" if t >= T["call"] else "ok", "[26][13][25]")

    if r.get("weight") is not None:
        w = r["weight"]
        y, y2, y3, w7 = at(R, d, -1, "weight"), at(R, d, -2, "weight"), at(R, d, -3, "weight"), near7(R, d, "weight")
        d1 = r1(w - y) if y is not None else None
        dp = r1(y - y2) if y is not None and y2 is not None else None
        d7 = r1(w - w7) if w7 is not None else None
        val = f"{w}kg (어제 {sg(d1)} · 7일 {sg(d7)})"
        if organ == "kidney":
            C = CFG["kidney"]
            if d1 is None and d7 is None:
                add("체중 변화", f"{w}kg", "어제·7일 전 기록이 있어야 비교", "hold", "[10][11][28]")
            else:
                hit = (d1 is not None and d1 >= C["w1Call"]) or \
                      (d1 is not None and dp is not None and d1 >= C["w2Each"] and dp >= C["w2Each"]) or \
                      (d7 is not None and d7 >= C["w7Call"])
                add("체중 변화", val, f"하루 +{C['w1Call']} · 2일 연속 +{C['w2Each']} · 7일 +{C['w7Call']} → 연락",
                    "call" if hit else "ok", "[10][11][28]")
        elif organ == "heart":
            C = CFG["heart"]
            g3 = [d1, dp, r1(y2 - y3) if y2 is not None and y3 is not None else None]
            if d1 is None and d7 is None:
                add("체중 변화", f"{w}kg", "어제·7일 전 기록이 있어야 비교", "hold", "[14]")
            else:
                hit = all(g is not None and g >= C["w3Each"] for g in g3) or (d7 is not None and d7 >= C["w7Call"])
                add("체중 변화", val, f"3일 연속 하루 +{C['w3Each']} 또는 7일 +{C['w7Call']} → 연락", "call" if hit else "ok", "[14]")
        elif organ == "liver":
            add("체중", val, "간이식은 체중 수치 기준 근거 없음 → 기록만 (부종은 증상으로 판정)", "ok", "[16]")

    if r.get("urine") is not None:
        b = baseline(R, d, "urine", 5)
        q = r["urine"] / b if b else None
        val = f"{r['urine']}mL" + (f" (평소 {round(b)}의 {round(q * 100)}%)" if b else "")
        if CC.get("urineRatio") is None:
            add("소변량", val, "수치 기준 근거 없음 → 기록만. '소변이 눈에 띄게 줄었음' 증상으로 판정", "ok", "[10][11]")
        elif b is None:
            add("소변량", val, "평소 값 계산에 앞선 기록 3회 필요", "hold", "센터 설정")
        else:
            add("소변량", val, f"평소의 {CC['urineRatio']}% 이하 → 연락", "call" if q * 100 <= CC["urineRatio"] else "ok", "센터 설정")

    if r.get("sbp") is not None and r.get("dbp") is not None:
        s, dd = r["sbp"], r["dbp"]
        bp = f"{s}/{dd}"
        if organ == "heart":
            C = CFG["heart"]
            add("혈압", bp, f"{C['sbpCall']}/{C['dbpCall']} 초과 또는 수축기 {C['sbpLow']} 미만 → 연락",
                "call" if s > C["sbpCall"] or dd > C["dbpCall"] or s < C["sbpLow"] else "ok", "[13]")
        else:
            C = CFG["kidney"]
            add("혈압", bp, f"{C['sbpCall']}/{C['dbpCall']}↑ 연락 · {C['sbpWarn']}/{C['dbpWarn']}↑ 주의(목표 초과)",
                "call" if s >= C["sbpCall"] or dd >= C["dbpCall"] else "warn" if s >= C["sbpWarn"] or dd >= C["dbpWarn"] else "ok",
                "[9][12]")

    if r.get("hr") is not None:
        C, h = CFG["heart"], r["hr"]
        add("안정 시 맥박", f"{h}회", f"{C['hrLow']} 미만 또는 {C['hrHigh']} 초과 → 연락 (이식 심장은 90~110이 흔함)",
            "call" if h < C["hrLow"] or h > C["hrHigh"] else "ok", "[13][14][29]")
        if CC.get("hrRise") is not None:
            b = baseline(R, d, "hr", 5)
            if b is None:
                add("평소 대비 맥박", f"{h}회", "평소 값 계산에 앞선 기록 3회 필요", "hold", "센터 설정")
            else:
                add("평소 대비 맥박", f"{h}회 (평소 {round(b)} · {sg(h - b, 0)})", f"평소보다 {CC['hrRise']}회 이상 빠름 → 주의",
                    "warn" if h - b >= CC["hrRise"] else "ok", "센터 설정")

    if r.get("fev1") is not None:
        C, b = CFG["lung"], baseline(R, d, "fev1", 7)
        if b is None:
            add("가정 FEV1", f"{r['fev1']}L", "기준선 계산에 앞선 기록 3회 필요", "hold", "[15][20]")
        else:
            drop = 1 - r["fev1"] / b
            fw = CC.get("fevWarn")
            lv = "call" if drop >= C["fevCall"] else ("warn" if fw is not None and drop * 100 >= fw else "ok")
            rule = f"기준선(앞선 7회 평균) 대비 {int(C['fevCall'] * 100)}%↓ 연락" + (f" · {fw}%↓ 주의(센터 설정)" if fw is not None else "") + \
                   " (20%↓가 3주 넘게 지속되면 만성 거부반응 진단 기준)"
            add("가정 FEV1", f"{r['fev1']}L (기준선 {b:.2f} · {sg(-drop * 100, 0)}%)", rule, lv, "[15][20][31]")

    for k, name, lv, why, src in symptoms(organ):
        if r.get(k):
            add(name, "있음", why, lv, src)

    if missed:
        add("면역억제제 복용", f"체크 안 됨 {len(missed)}회", "복용 시간이 지났는데 체크 없음 → 주의", "warn", "[3][4]")

    lv = "ok"
    for x in it:
        if x["lv"] != "hold" and RANK[x["lv"]] > RANK[lv]:
            lv = x["lv"]
    if lv == "ok" and any(x["lv"] == "hold" for x in it):
        lv = "hold"
    return {"lv": lv, "items": it}


def lab_alerts(organ, labs, target, last_check, day_no, today):
    """검사 결과·정기검사 알림. labs: [{'k','date','v'}]"""
    a = []

    def L(k):
        return sorted([l for l in labs if l["k"] == k], key=lambda x: x["date"])

    tac = L("tac")
    if tac:
        last = tac[-1]
        if last["v"] < target[0] or last["v"] > target[1]:
            a.append(("call", f"타크로리무스 {last['v']}ng/mL ({last['date']}) — 센터 목표 {target[0]}~{target[1]} 밖. 용량 변경 지시가 있는지 확인", "[2][21]", "tac"))
    if len(tac) >= 3:
        v = sd([x["v"] for x in tac[-5:]])
        if v >= CFG["lab"]["mlvi"]:
            a.append(("warn", f"타크로리무스 농도 변동(표준편차) {v:.1f} — 2.0 이상은 거부반응·복약 불규칙과 관련. 복약 시간 점검", "[41]", "mlvi"))
    cr = L("cr")
    if len(cr) >= 2:
        n = cr[-1]["v"]
        prev = [x["v"] for x in cr[-1 - CFG["lab"]["crN"]:-1]]
        b = avg(prev)
        if b > 0 and (n - b) / b >= CFG["lab"]["crRise"]:
            a.append(("call", f"크레아티닌 {n} — 직전 {len(prev)}회 평균({b:.2f})보다 {round((n - b) / b * 100)}% 높음", "[2][40]", "cr"))
    for c in check_due(organ, last_check, day_no, today):
        if c["due"]:
            a.append(("warn", f"{c['name']}: {str(c['ago']) + '일 전에 받음' if c['last'] else '기록 없음'} — 권고 주기 {c['every']}일", c["src"], "due"))
    return a


def check_due(organ, last_check, day_no, today):
    out = []

    def add(k, name, every, src):
        if not every:
            return
        l = last_check.get(k) or ""
        ago = diff_d(l, today) if l else None
        out.append({"k": k, "name": name, "every": every, "last": l, "ago": ago,
                    "due": (day_no >= every) if ago is None else (ago >= every), "src": src})

    if organ == "kidney":
        add("bk", "BK 바이러스 혈액검사", 30 if day_no < 270 else 90 if day_no < 730 else None, "[35]")
    if organ == "heart":
        add("angio", "관상동맥 혈관 검사", 365, "[39]")
    if organ == "liver":
        add("afp", "간암 재발 추적 (AFP·영상)", 180, "[24]")
    return out


# ---------------- 검증용 가상 환자 (실제 사람 자료 아님) ----------------
VP = [
    {"id": "A", "organ": "heart", "tx": 120, "desc": "심장, 맥박 105회 — 일반인이면 빠른 맥박이지만 신경이 끊긴 이식 심장에선 흔한 값",
     "why": "오경보를 내지 않는지", "expect": "ok", "base": {"weight": 70.2, "hr": 100, "sbp": 118, "dbp": 76, "temp": 36.6}, "today": {"hr": 105}},
    {"id": "B", "organ": "liver", "tx": 45, "desc": "간 이식 45일째, 열 없이 오른쪽 윗배 통증만",
     "why": "면역억제로 열이 안 나도 담도 합병증 신호를 잡는지", "expect": "call", "base": {"weight": 58.2, "temp": 36.6}, "today": {"ruq": True, "temp": 36.8}},
    {"id": "C", "organ": "kidney", "tx": 186, "desc": "신장, 체중이 이틀 연속 +0.9kg — 하루 기준(+1.4kg)엔 못 미침",
     "why": "하루 값이 아니라 연속 패턴을 잡는지", "expect": "call", "base": {"weight": 61.2, "urine": 1800, "sbp": 120, "dbp": 72, "temp": 36.6},
     "prev": {-8: {"weight": 61.4}, -7: {"weight": 61.4}, -6: {"weight": 61.4}, -2: {"weight": 61.3}, -1: {"weight": 62.2}}, "today": {"weight": 63.1}},
    {"id": "D", "organ": "lung", "tx": 6, "desc": "폐 이식 6일째, 기록 2회뿐이고 FEV1이 직전보다 낮음",
     "why": "기준선이 없을 때 섣불리 판정하지 않는지", "expect": "hold", "base": {"fev1": 1.90, "temp": 36.7}, "days": [-3], "today": {"fev1": 1.70}},
    {"id": "E", "organ": "kidney", "tx": 900, "desc": "신장 2년 반, 수치는 모두 정상인데 아침 면역억제제 체크 없음",
     "why": "수치가 정상이어도 복약 누락을 놓치지 않는지", "expect": "warn", "base": {"weight": 61.2, "urine": 1800, "sbp": 120, "dbp": 72, "temp": 36.6},
     "today": {}, "missed": ["09:00 타크로리무스"]},
]
AMP = {"weight": .15, "urine": 80, "sbp": 4, "dbp": 3, "temp": .15, "hr": 2, "fev1": .03}
INT_KEYS = {"urine", "sbp", "dbp", "hr"}


def vp_records(p, today):
    R = {}
    days = p.get("days") or list(range(-13, 0))
    for i, o in enumerate(days):
        r = {}
        for k, b in p["base"].items():
            v = b + AMP[k] * math.sin(i * 1.7 + len(k))
            r[k] = round(v, 2) if k == "fev1" else round(v) if k in INT_KEYS else round(v, 1)
        r.update(p.get("prev", {}).get(o, {}))
        R[add_d(today, o)] = r
    R[today] = {**p["base"], **p["today"]}
    return R


def run_validation(today):
    out = []
    for p in VP:
        e = evaluate(p["organ"], vp_records(p, today), today, missed=p.get("missed"))
        out.append((p, e, e["lv"] == p["expect"]))
    return out
