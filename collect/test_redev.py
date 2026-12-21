"""collect/redev.py 시험: 지번·주소 읽기와 잇기 규칙"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import redev  # noqa: E402

assert redev.bon("60-3") == "60" and redev.bon("산 12-1") == "12" and redev.bon("") == ""
assert redev.cy_spots("서울특별시 서초구 잠원동 59-10번지 외 3필지") == {("잠원동", "59")}
assert ("반포동", "1109") in redev.cy_spots("서울특별시 서초구 반포동 1109번지 일대")
assert ("도곡동", "540") in redev.cy_spots("서울특별시 강남구 도곡동 540번지 일대(도곡삼호아파트 재건축정비사업조합)")
assert redev.norm("래미안 원베일리(조합원 취소분)") == redev.norm("래미안원베일리")


def apt(i, n, u, j, y, last, cnt=10):
    return {"id": i, "n": n, "u": u, "j": j, "y": y, "c": cnt, "t": [[84, cnt, last, 100000, 5, 100000, last, 0, 0]]}


CUT = 20251221
pos = {"G|old": [127.0, 37.5], "G|new": [127.0005, 37.5], "G|far": [127.02, 37.5], "G|side": [127.0, 37.5004]}
apts = [apt("old", "신반포8", "잠원동", "60-3", 1981, 20211006), apt("new", "메이플자이", "잠원동", "60-3", 2025, 20261111),
        apt("live", "신반포27", "잠원동", "60-9", 1985, 20261204),          # 아직 거래되는 옛 단지는 건드리지 않는다
        apt("side", "옆신축", "잠원동", "99-1", 2019, 20261101),
        apt("near", "한신타운", "잠원동", "60-4", 1989, 20250703)]      # 새 단지 준공 해(2025)에도 거래됨 → 다른 단지
r = redev.link_geo("G", apts, pos, [], {}, CUT)
assert r["old"][:3] == ["apt", "new", "메이플자이"], r
assert "live" not in r and "near" not in r, r

# 새 단지가 아직 없으면 청약 주소로 잇는다
sites = [{"id": "C1", "name": "오티에르 반포", "addr": "서울특별시 서초구 잠원동 59-10번지 외 3필지", "notice": "2026-03-31", "movein": "202607", "redev": True}]
r = redev.link_geo("G", [apt("o21", "신반포21", "잠원동", "59-10", 1984, 20210219)], {}, sites, {}, CUT)
assert r["o21"] == ["cy", "C1", "오티에르 반포", "202607", "청약 주소"], r
# 청약 이름이 이미 준공된 단지 이름과 같으면 그 단지로 잇는다
sites2 = [{"id": "C2", "name": "잠실 래미안아이파크", "addr": "서울특별시 송파구 신천동 20-4번지 일대", "notice": "2024-10-11", "redev": True}]
r = redev.link_geo("G", [apt("jj", "진주", "신천동", "20-4", 1980, 20210218), apt("jn", "잠실래미안아이파크", "잠실동", "1-1", 2025, 20261101)], {}, sites2, {}, CUT)
assert r["jj"][:3] == ["apt", "jn", "잠실래미안아이파크"], r
# 2000년대 단지·거리가 먼 신축은 잇지 않는다
r = redev.link_geo("G", [apt("o", "대성유니드", "서초동", "1487-121", 2005, 20201201), apt("n", "LOFT1487", "서초동", "1487-1", 2022, 20261101)], {}, [], {}, CUT)
assert r == {}, r
r = redev.link_geo("G", [apt("old", "옛", "잠원동", "1-1", 1981, 20211006), apt("far", "먼신축", "잠원동", "2-1", 2025, 20261101)], pos, [], {}, CUT)
assert r == {}, r
print("redev 시험 통과")
