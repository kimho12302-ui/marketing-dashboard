"""창구 수집기: 한 창구(채널)에서 받을 것을 한 명령으로 받는다. 부분마다 성공·실패를 따로 남기고, 하나가 죽어도 나머지는 받는다.

2026-11-27 김호 「창구 하나에 수집 하나」(볼트 Work/PPMI/projects/마케팅-대시보드/수집경로-지도-2026-11-27.md).
전에는 워크플로 스텝이 스크립트마다 따로였다(네이버 다섯·메타 둘·GA4 둘).

    python scripts/channel_collect.py <naver|meta|ga4> [START END]

부분 스크립트·심박·적재 표는 그대로다. 이 파일은 창구의 입구를 하나로 모은 것이다(1단계).
같은 API 를 한 번만 부르게 합치는 일(부분 사이 중복 호출 제거)은 다음 단계다.

GitHub Actions 에서는 부분 하나가 끝날 때마다 GITHUB_OUTPUT 에 <부분>=success|failure 를 남긴다. 워크플로 마지막
「실패 스텝 요약」이 이 값을 옛 스텝 이름 그대로 텔레그램에 낸다. 종료 코드: 0 전부 성공 · 1 하나라도 실패 · 2 사용법.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))

# 채널 → (부분 키, 스크립트, 날짜 인자를 넘기나, 추가 인자, 정기 회차 제한 초)
# 정기 회차 제한은 실측 최대의 약 1.5배(네이버: SA 6분·밸런스랩 3분·키워드 8분·검색어 7.5분·등록 3.5분,
# 메타 21초·인스타 56초·GA4 각 5초, 2026-11-27 회차). 잡 전체가 30분 제한이라 한 부분이 멈춰 뒤 스텝까지
# 잘리지 않게 한다(Fable 검수 M2). 메타·GA4 는 옛 워크플로처럼 날짜 인자를 넘기지 않는다(스크립트 기본 창).
CHANNELS = {
    # 네이버 검색광고 두 계정(main 3158060 · balancelab 800812)
    "naver": [
        ("campaign_main", "sync_naver_sa.py", True, [], 540),
        ("campaign_balancelab", "sync_naver_sa_balancelab.py", True, [], 300),
        ("keywords", "sync_naver_keywords.py", True, ["--apply"], 720),
        ("search_terms", "sync_naver_search_terms.py", True, ["--apply"], 720),
        ("registered", "sync_naver_sa_keywords.py", False, ["--apply"], 360),
    ],
    # 메타(같은 META_ADS_TOKEN): 광고 소재·캠페인(심박 meta) + 인스타그램 게시물(심박 instagram_content)
    "meta": [
        ("meta_ads", "sync_meta_api.py", False, [], 300),
        ("content_instagram", "sync_content_instagram.py", False, [], 300),
    ],
    # GA4 Data API: 카페24 퍼널 + UTM
    "ga4": [
        ("ga4_funnel", "sync_ga4_funnel.py", False, [], 180),
        ("ga4_utm", "sync_ga4_utm.py", False, [], 180),
    ],
}
BACKFILL_FACTOR = 4


def run_part(key: str, script: str, with_dates: bool, extra: list, timeout: int, dates: list) -> dict:
    args = [sys.executable, os.path.join(HERE, script), *(dates if with_dates else []), *extra]
    print(f"\n========== {key} ({script}) ==========", flush=True)
    t0 = time.time()
    try:
        # 부분 출력은 그대로 흘려보낸다(Actions 로그에서 부분별로 읽힌다)
        res = subprocess.run(args, timeout=timeout, env={**os.environ, "PYTHONUTF8": "1"})
        code = res.returncode
        why = "" if code == 0 else f"exit {code}"
    except subprocess.TimeoutExpired:
        code, why = 124, f"{timeout}초 초과"
    except Exception as e:  # noqa: BLE001 - 한 부분이 죽어도 나머지는 돈다
        code, why = 1, f"실행 오류: {e}"
    sec = round(time.time() - t0)
    print(f"---------- {key}: {'성공' if code == 0 else '실패 ' + why} ({sec}초)", flush=True)
    return {"part": key, "ok": code == 0, "code": code, "why": why, "sec": sec}


def write_output(r: dict) -> None:
    """부분 하나가 끝날 때마다 바로 GITHUB_OUTPUT 에 남긴다. 잡 제한에 스텝이 잘려도 끝난 부분의 실패는 알림에 잡힌다(Fable 검수 M1)."""
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(f"{r['part']}={'success' if r['ok'] else 'failure'}\n")


def main(argv: list) -> int:
    if not argv or argv[0] not in CHANNELS:
        print(f"사용법: channel_collect.py <{'|'.join(CHANNELS)}> [START END]")
        return 2
    parts = CHANNELS[argv[0]]
    argv = argv[1:]
    args = [a for a in argv if a and not a.startswith("-")]
    if len(args) == 1 or len(args) > 2:
        print(f"사용법: channel_collect.py <채널> [START END]  (날짜는 둘 다 주거나 둘 다 뺀다) 받은 것: {args}")
        return 2
    dates = args
    if dates and not any(d for _, _, d, _, _ in parts):
        print(f"참고: 이 채널은 날짜 인자를 쓰지 않는다. {dates} 는 무시하고 스크립트 기본 창으로 받는다")
        dates = []
    results = []
    for k, s, d, e, t in parts:
        r = run_part(k, s, d, e, t * (BACKFILL_FACTOR if dates else 1), dates)
        write_output(r)
        results.append(r)
    summary = {"ok": all(r["ok"] for r in results), "dates": dates or "기본 창", "parts": results}
    print("\n" + json.dumps(summary, ensure_ascii=False))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
