"""확인용 2: 법정동 코드 목록을 구하고, 시범 동 몇 곳의 주택인허가 줄을 대지(지번)별로 묶어 본다. 키와 주소는 출력하지 않는다."""
import collections
import json
import os
import time
import urllib.parse
import urllib.request

key = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
if not key:
    raise SystemExit("DATA_GO_KR_KEY 없음")
BASE = "https://apis.data.go.kr/1613000/HsPmsHubService/"


def call(op, **q):
    q = {"serviceKey": key, "_type": "json", "numOfRows": "100", "pageNo": "1", **q}
    last = ""
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(BASE + op + "?" + urllib.parse.urlencode(q), headers={"User-Agent": "Mozilla/5.0"}), timeout=40) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
            res = d.get("response") or d
            bod = res.get("body") or {}
            items = bod.get("items") or {}
            items = items.get("item") if isinstance(items, dict) else items
            if isinstance(items, dict):
                items = [items]
            return items or [], int(bod.get("totalCount") or 0), (res.get("header") or {}).get("resultCode")
        except Exception as e:  # noqa: BLE001
            last = type(e).__name__ + " " + str(getattr(e, "code", ""))
            time.sleep(1.5 + 2 * k)
    return None, 0, "실패 " + last


def all_rows(op, **q):
    out, page, calls = [], 1, 0
    while True:
        items, total, code = call(op, pageNo=str(page), **q)
        calls += 1
        if items is None:
            print("    !", code)
            break
        out += items
        if len(out) >= total or not items or page >= 30:
            break
        page += 1
        time.sleep(0.25)
    return out, calls


# ① 법정동 코드 목록
t0 = time.time()
import PublicDataReader as pdr  # noqa: E402

df = pdr.code_bdong()
print("법정동 코드표:", df.shape, list(df.columns), f"{time.time() - t0:.1f}초")
print(df.head(3).to_dict("records"))
live = df[df["말소일자"].astype(str).str.strip().isin(["", "nan", "None"])] if "말소일자" in df.columns else df
code = live["법정동코드"].astype(str)
print("살아 있는 코드", len(live), "· 읍면동·리(뒤 5자리가 00000 아님)", int((code.str[5:] != "00000").sum()), "· 리(끝 2자리 00 아님)", int((code.str[8:] != "00").sum()), "· 시군구", code.str[:5].nunique())


def find(sgg, name):
    m = live[(live["시군구명"].astype(str).str.contains(sgg)) & ((live["읍면동명"].astype(str) == name) | (live["동리명"].astype(str) == name))]
    return [(str(r["법정동코드"])[:5], str(r["법정동코드"])[5:], f'{r["시군구명"]} {r["읍면동명"]} {r["동리명"]}'.replace("nan", "").strip()) for _, r in m.iterrows()]


# ② 시범 동: 2019년부터의 줄을 대지별로 묶기
pilots = [("강남구", "개포동"), ("양주시", "옥정동"), ("양주시", "덕계동"), ("양주시", "회정동"), ("화성시", "오산동"), ("화성시", "영천동"), ("수지구", "풍덕천동"), ("수지구", "신봉동"), ("평택시", "고덕동"), ("남양주시", "진접읍")]
for sgg, name in pilots:
    for g, b, label in find(sgg, name)[:2]:
        rows, calls = all_rows("getHpBasisOulnInfo", sigunguCd=g, bjdongCd=b, startDate="20190101", endDate="20261231")
        allc = call("getHpBasisOulnInfo", sigunguCd=g, bjdongCd=b, numOfRows="1")[1]
        ap = sorted(str(r.get("apprvDay") or "") for r in rows)
        cr = sorted(str(r.get("crtnDay") or "") for r in rows)
        print(f"\n■ {label} ({g}-{b}) 전체 {allc}줄 · 2019~ {len(rows)}줄(호출 {calls}) · 승인일 {ap[0] if ap else ''}~{ap[-1] if ap else ''} · 생성일 {cr[0] if cr else ''}~{cr[-1] if cr else ''} · 용도 {collections.Counter(str(r.get('purpsCdNm')) for r in rows).most_common(4)}")
        lots = collections.defaultdict(list)
        for r in rows:
            lots[(r.get("platGbCd"), r.get("bun"), r.get("ji"), r.get("splotNm"), r.get("block"), r.get("lot"))].append(r)
        big = sorted(lots.items(), key=lambda kv: -max(int(x.get("totHhldCnt") or 0) for x in kv[1]))
        print(f"   대지 {len(lots)}곳 · 세대수>0 인 대지 {sum(1 for _, v in lots.items() if any(int(x.get('totHhldCnt') or 0) > 0 for x in v))} · 30세대 이상 {sum(1 for _, v in lots.items() if any(int(x.get('totHhldCnt') or 0) >= 30 for x in v))}")
        for kk, v in big[:7]:
            hh = max(int(x.get("totHhldCnt") or 0) for x in v)
            nm = collections.Counter(str(x.get("bldNm") or "").strip() for x in v if str(x.get("bldNm") or "").strip()).most_common(2)
            g1 = lambda f: sorted({str(x.get(f)) for x in v if x.get(f) not in (None, "", " ")})
            print(f"   · {v[0].get('platPlc')} [{kk[3] or ''} {kk[4] or ''} {kk[5] or ''}] 줄 {len(v)} · 세대 {hh} · 동수 {max(int(x.get('mainBldCnt') or 0) for x in v)} · 이름 {nm} · 승인 {g1('apprvDay')[:3]}…{g1('apprvDay')[-1:]} · 착공예정 {g1('stcnsSchedDay')[-2:]} · 착공 {g1('stcnsDay')[-2:]} · 사용검사예정 {g1('useInsptSchedDay')[-1:]} · 사용검사 {g1('useInsptDay')[-2:]}")
        zero = [v for _, v in lots.items() if not any(int(x.get("totHhldCnt") or 0) > 0 for x in v)]
        if zero:
            z = zero[0]
            print("   세대수 0 인 대지 예:", json.dumps({k: v for k, v in z[0].items() if v not in (None, "", " ", 0)}, ensure_ascii=False)[:420], "· 줄", len(z))
            pk = z[0].get("mgmHsrgstPk")
            d, _, _ = call("getHpDongOulnInfo", sigunguCd=g, bjdongCd=b, bun=str(z[0].get("bun") or ""), ji=str(z[0].get("ji") or ""), numOfRows="50")
            if d:
                hk = [k for k in d[0] if k.startswith("hhldCnt")]
                print("   그 지번의 동별개요", len(d), "줄 · 세대 합", {k: sum(int(x.get(k) or 0) for x in d) for k in hk if sum(int(x.get(k) or 0) for x in d)}, "· 이름", collections.Counter(str(x.get("bldNm")) for x in d).most_common(2), "· 같은 PK 줄", sum(1 for x in d if x.get("mgmHsrgstPk") == pk))
        time.sleep(0.3)
