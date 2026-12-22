"""사다리 요약 시험: 84㎡만, 1년 넘은 거래는 빼고, 세대수 잇기, 청약 거주 구분 더하기."""
import json, os, subprocess, sys, tempfile
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
d0 = lambda n: int((datetime.now() - timedelta(days=n)).strftime("%Y%m%d"))


def main():
    with tempfile.TemporaryDirectory() as d:
        D = Path(d)
        for k in ("apt", "apt_kapt", "rent_apt"):
            (D / k).mkdir()
        apts = [{"id": f"a{i}", "n": f"단지{i}", "t": [[84, 5, d0(30), 50000 + i * 1000, 5, 60000, d0(30), 3, 0], [59, 9, d0(10), 30000, 3, 30000, d0(10), 2, 0]]} for i in range(5)]
        apts.append({"id": "old", "n": "오래된", "t": [[84, 2, d0(500), 99999, 5, 99999, d0(500), 0, 0]]})
        apts.append({"id": "two", "n": "두면적", "t": [[84, 2, d0(200), 70000, 5, 0, 0, 1, 0], [85, 2, d0(20), 71000, 5, 0, 0, 1, 0]]})
        (D / "apt" / "31999.json").write_text(json.dumps({"apts": apts}), encoding="utf-8")
        (D / "apt_kapt" / "31999.json").write_text(json.dumps({"apts": {"a0": [800, 9, "2015", "", "", "K1"], "two": [1200, 12, "2019", "", "", "K2"]}}), encoding="utf-8")
        rent = {f"a{i}": [[84, 10 + i, 30000 + i * 500, d0(9), 31000, 0, 0, 0], [59, 3, 20000, d0(9), 20000, 0, 0, 0]] for i in range(4)}
        rent["two"] = [[84, 1, 40000, d0(5), 40000, 0, 0, 0], [85, 6, 41000, d0(5), 41000, 0, 0, 0]]
        (D / "rent_apt" / "31999.json").write_text(json.dumps({"apts": rent}), encoding="utf-8")
        cy = {"apt": [{"id": "2026000001", "cmpet": [{"ty": "84A", "rank": 1, "res": "01", "req": 100}, {"ty": "84A", "rank": 1, "res": "02", "req": 40},
                                                    {"ty": "84B", "rank": 1, "res": "03", "req": 10}, {"ty": "84A", "rank": 2, "res": "01", "req": 999}]},
                      {"id": "2026000002", "cmpet": []}]}
        (D / "cheongyak_full.json").write_text(json.dumps(cy), encoding="utf-8")
        r = subprocess.run([sys.executable, str(HERE / "ladder.py")], env=dict(os.environ, LADDER_DATA_DIR=d), capture_output=True, text=True)
        print(r.stdout, r.stderr[-800:])
        assert r.returncode == 0
        o = json.loads((D / "ladder.json").read_text(encoding="utf-8"))
    g = o["g"]["31999"]
    assert g[0] == [500, 510, 520, 530, 540, 710], g[0]          # 백만원, 오름차순, 1년 넘은 건 빠짐, 84·85 중 최근 것
    assert g[1] == [800, 0, 0, 0, 0, 1200], g[1]
    assert g[2] == [300, 305, 310, 315, 410] and g[3] == [800, 0, 0, 0, 1200], (g[2], g[3])   # 전세: 계약이 많은 면적
    assert o["cyres"] == {"2026000001": [100, 10, 40]}, o["cyres"]
    print("사다리 요약 시험 통과")


main()
