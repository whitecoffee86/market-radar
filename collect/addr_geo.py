"""분양 주소(청약홈 HSSPLY_ADRES)를 지도 시군구 코드(geo.json, 2018년 경계)로 바꾼다.

주소는 '경기도 수원시 영통구 원천동 …'처럼 쓰지만, 줄임말('김포 …')·사업지구 이름('행정중심복합도시 …')·
2018년 뒤 바뀐 행정구역(인천 영종구·서해구·검단구, 화성시·부천시의 구, 대구 군위군, 전남광주통합특별시)이 섞여 있다.
시군구를 정할 수 없으면(구가 여럿인 시인데 구가 안 적힘 등) None.
"""
import json
import os
import re

SIDO_FULL = [
    ("서울", "11", ["서울특별시", "서울시", "서울"]), ("부산", "21", ["부산광역시", "부산"]), ("대구", "22", ["대구광역시", "대구"]),
    ("인천", "23", ["인천광역시", "인천"]), ("광주", "24", ["광주광역시"]), ("대전", "25", ["대전광역시", "대전"]),
    ("울산", "26", ["울산광역시", "울산"]), ("세종", "29", ["세종특별자치시", "세종", "행정중심복합도시"]),
    ("경기", "31", ["경기도", "경기"]), ("강원", "32", ["강원특별자치도", "강원도", "강원"]), ("충북", "33", ["충청북도", "충북"]),
    ("충남", "34", ["충청남도", "충남"]), ("전북", "35", ["전북특별자치도", "전라북도", "전북"]), ("전남", "36", ["전라남도", "전남"]),
    ("경북", "37", ["경상북도", "경북"]), ("경남", "38", ["경상남도", "경남"]), ("제주", "39", ["제주특별자치도", "제주도", "제주"]),
]
HINT = {k: c for k, c, _ in SIDO_FULL}
GJ_GU = {"동구": "24010", "서구": "24020", "남구": "24030", "북구": "24040", "광산구": "24050"}   # 광주 자치구
# 2018년 지도 뒤에 생기거나 바뀐 이름 → 지도 코드
NEW = [("인천", "영종구", "23010"), ("인천", "제물포구", "23010"), ("인천", "서해구", "23080"), ("인천", "검단구", "23080"),
       ("인천", "검단", "23080"), ("인천", "영종", "23010"), ("경기", "화성", "31240"), ("경기", "부천시", "31050"), ("대구", "군위군", "37310")]


class AddrGeo:
    def __init__(self, geo_path=None):
        recs = json.load(open(geo_path or os.environ.get("GEO_JSON", "geo.json"), encoding="utf-8"))
        self.by_sido = {}
        for r in recs:
            if r["t"] == "sgg":
                self.by_sido.setdefault(r["c"][:2], []).append((r["c"], r["n"]))
        self.city_kids = {}
        for s, L in self.by_sido.items():
            for c, n in L:
                p = n.split(" ")
                if len(p) == 2:
                    self.city_kids.setdefault((s, p[0]), []).append(c)

    def sido_of(self, a, hint):
        a2 = a.replace(" ", "")
        if a2.startswith("전남광주통합특별시") or a2.startswith("광주광역시") or a2.startswith("광주연구개발특구"):
            return "GJ"
        if a2.startswith("인천검단"):
            return "23"
        for _, code, names in SIDO_FULL:
            for nm in names:
                if a2.startswith(nm):
                    return code
        return HINT.get(hint)

    def __call__(self, addr, hint=None):
        if not addr:
            return None
        a = re.sub(r"\s+", " ", str(addr)).strip()
        if a.replace(" ", "").startswith("인천검단"):
            return "23080"
        s = self.sido_of(a, hint)
        words = set(re.findall(r"[가-힣]+", a))
        if s == "GJ":                                           # 광주·전남(통합 뒤 주소 포함)
            for gu, code in GJ_GU.items():
                if gu in words:
                    return code
            s = "36"                                            # 전남 시군(광주연구개발특구 … 장성군 등)
            if a.replace(" ", "").startswith("광주광역시"):
                return None
        for sd, nm, code in NEW:
            if HINT.get(sd) == s and (nm in words or any(w.startswith(nm) for w in words)):
                return code
        if s == "29":
            return "29010"
        cands = self.by_sido.get(s) if s else None
        if not cands:                                           # 시도를 모르면 전국에서 이름이 하나뿐인 시군구
            hits = set()
            for L in self.by_sido.values():
                for c, n in L:
                    for key in self._keys(n):
                        if key in words:
                            hits.add(c)
            return hits.pop() if len(hits) == 1 else None
        for c, n in cands:                                      # '수원시 영통구'
            p = n.split(" ")
            if len(p) == 2 and p[0] in words and p[1] in words:
                return c
        hits = set()
        for c, n in cands:
            p = n.split(" ")
            last = p[-1]
            if last in words and (len(p) == 1 or not any((s, x) in self.city_kids for x in [last])):
                hits.add(c)
        if len(hits) == 1:
            return hits.pop()
        for c, n in cands:                                      # 줄임말: '김포' → 김포시, '원주무실' → 원주시
            if len(n.split(" ")) == 1 and n[-1] in "시군" and len(n) >= 3 and any(w.startswith(n[:-1]) for w in words):
                return c
        return None

    @staticmethod
    def _keys(n):
        p = n.split(" ")
        ks = {n, p[-1]} if len(p) == 1 else {p[0] + " " + p[1]}
        if len(p) == 1 and n[-1] in "시군" and len(n) >= 3:
            ks.add(n[:-1])
        return ks
