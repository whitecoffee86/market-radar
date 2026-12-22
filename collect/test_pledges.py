"""공약 수집 시험: 가짜 선관위 서버로 페이지 넘기기, 시장 공약을 구마다 붙이기, 새 자치구 별칭, 주제 붙이기."""
import json, os, subprocess, sys, tempfile, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))

GEO = [{"t": "sido", "c": "31", "n": "경기"},
       {"t": "sgg", "c": "31011", "n": "수원시 장안구"}, {"t": "sgg", "c": "31014", "n": "수원시 영통구"},
       {"t": "sgg", "c": "31260", "n": "양주시"}, {"t": "sgg", "c": "23010", "n": "중구"}, {"t": "sgg", "c": "23020", "n": "동구"},
       {"t": "sgg", "c": "37310", "n": "군위군"}]

WIN = {
    "3": [{"huboid": "h1", "sdName": "경기도", "sggName": "경기도", "name": "가도지사", "jdName": "가당"}],
    "4": [{"huboid": "h2", "sdName": "경기도", "sggName": "수원시", "name": "나시장", "jdName": "나당"},
          {"huboid": "h3", "sdName": "경기도", "sggName": "양주시", "name": "다시장", "jdName": "가당"},
          {"huboid": "h4", "sdName": "인천광역시", "sggName": "제물포구", "name": "라구청장", "jdName": "나당"},
          {"huboid": "h5", "sdName": "대구광역시", "sggName": "군위군", "name": "마군수", "jdName": "가당"},
          {"huboid": "h6", "sdName": "경기도", "sggName": "없는시", "name": "바시장", "jdName": "가당"}],
    "11": [{"huboid": "h7", "sdName": "경기도", "sggName": "경기도", "name": "사교육감", "jdName": ""}],
}
PR = {
    "h2": {"prmsCnt": "2", "prmsOrd1": "1", "prmsRealmName1": "교통", "prmsTitle1": "신분당선 연장 조기 착공",
           "prmmCont1": "<p>□ 목 표 : 호매실까지  신분당선\n연장 ○ 국비 확보</p>", "prmsOrd2": "2", "prmsTitle2": "반값 생활비", "prmmCont2": "산업생태계 전환과 버스비 지원"},
    "h3": {"prmsOrd1": "1", "prmsTitle1": "옥정 대학병원 유치", "prmsRealmName1": "의료"},
}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
        assert q["serviceKey"] == "가짜키" and q["sgId"] == "20260603"
        if "getWinnerInfoInqire" in self.path:
            all_ = WIN[q["sgTypecode"]]
            n, p = int(q["numOfRows"]), int(q["pageNo"])
            items = all_[(p - 1) * 2:(p - 1) * 2 + 2]      # 서버가 한 쪽에 2명씩만 준다고 치고 페이지 넘기기 확인
            body = {"items": {"item": items}, "totalCount": len(all_)}
        else:
            it = PR.get(q["cnddtId"])
            body = {"items": {"item": [it]} if it else "", "totalCount": 1 if it else 0}
        b = json.dumps({"response": {"header": {"resultCode": "INFO-00"}, "body": body}}, ensure_ascii=False).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b)


def main():
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory() as d:
        gp = os.path.join(d, "geo.json")
        json.dump(GEO, open(gp, "w", encoding="utf-8"), ensure_ascii=False)
        env = dict(os.environ, DATA_GO_KR_KEY="가짜키", NEC_BASE=f"http://127.0.0.1:{srv.server_port}", GEO_JSON=gp, PLEDGE_DATA_DIR=d)
        r = subprocess.run([sys.executable, os.path.join(HERE, "pledges.py")], env=env, capture_output=True, text=True)
        print(r.stdout[-1500:], r.stderr[-1500:])
        assert r.returncode == 0
        o = json.load(open(os.path.join(d, "pledges.json"), encoding="utf-8"))
    W = o["w"]
    assert len(W) == 7, len(W)
    sw = W[o["g"]["31011"][0]]
    assert sw[3] == "나시장" and o["g"]["31014"] == o["g"]["31011"], o["g"]       # 수원시장 공약은 모든 구에
    p = sw[5][0]
    assert p[1] == "교통" and p[2] == "신분당선 연장 조기 착공" and p[3] == "호매실까지 신분당선 연장 · 국비 확보" and "rail" in p[4], p
    assert sw[5][1][2] == "반값 생활비" and sw[5][1][4] == "road", sw[5][1]   # 제목에 없으면 내용의 교통만, 생태계는 공원 아님
    assert "medical" in W[o["g"]["31260"][0]][5][0][4]
    assert W[o["g"]["23010"][0]][3] == "라구청장" and o["g"]["23020"] == o["g"]["23010"]   # 제물포구 → 중구·동구
    assert W[o["g"]["37310"][0]][3] == "마군수"                                          # 대구 군위군 → 지도의 경북 군위군
    assert o["miss"] == ["경기도 없는시"], o["miss"]
    assert [W[i][3] for i in o["s"]["31"]] == ["가도지사", "사교육감"]
    assert W[o["s"]["31"][1]][0] == 11 and W[o["s"]["31"][1]][5] == []
    print("공약 수집 시험 통과")


main()
