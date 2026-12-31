"""인스타그램 콘텐츠 성과 → content_performance 수집.

- 소유 계정(ironpet/balancelab): /me/accounts 로 IG id 확보 → media(좋아요+댓글)
- 비소유(nutty): Business Discovery 로 공개 데이터(댓글만, 좋아요/노출 불가)
- content_type = 미디어 포맷(image/video/carousel/reel) ← 대시보드 페이지가 이 값으로 그림
- 게시물수/참여 = 게시일 기준 집계, 팔로워 = 오늘 스냅샷
- 노출(impressions 컬럼) = 소유 계정 per-media reach (instagram_manage_insights 권한).
  discovery(너티)는 insights 불가 → 노출 0 유지. 실패 시 0 (가짜값 안 넣음)

토큰: 환경변수 META_ADS_TOKEN (GitHub Secrets / 로컬 export)
사용: python sync_content_instagram.py [since YYYY-MM-DD]
"""
import os
import sys
import datetime
from collections import defaultdict

import requests
from supabase import create_client

sys.stdout.reconfigure(encoding="utf-8")

GRAPH = "https://graph.facebook.com/v19.0"
TOKEN = os.environ.get("META_ADS_TOKEN", "")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "https://phcfydxgwkmjiogerqmm.supabase.co")
SUPABASE_KEY = os.environ.get(
    "SUPABASE_KEY",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InBoY2Z5ZHhnd2ttamlvZ2VycW1tIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NzM1Njg4NjQsImV4cCI6MjA4OTE0NDg2NH0.M0ThTSK0kBvN71rccvzQpr3dQuL52oRs_Tj9MT7VWRg",
)

# 브랜드 → IG 사용자명
USERNAMES = {
    "balancelab": "balancelab_official",
    "ironpet": "ironpet_official",
    "nutty": "nut.ty_official",
}

DRY_RUN = os.environ.get("DRY_RUN") == "1"


def fmt_type(media_type, product_type):
    if (product_type or "").upper() == "REELS":
        return "reel"
    m = (media_type or "").upper()
    return {"IMAGE": "image", "VIDEO": "video", "CAROUSEL_ALBUM": "carousel"}.get(m, "image")


def get_owned():
    """소유 IG 계정 {username: ig_id}"""
    r = requests.get(f"{GRAPH}/me/accounts", params={
        "fields": "instagram_business_account{id,username}", "access_token": TOKEN, "limit": 50}, timeout=30)
    out = {}
    for pg in r.json().get("data", []):
        ig = pg.get("instagram_business_account")
        if ig and ig.get("username"):
            out[ig["username"]] = ig["id"]
    return out


def fetch_owned(ig_id):
    """소유 계정 media 전체(페이지네이션) + 팔로워"""
    prof = requests.get(f"{GRAPH}/{ig_id}", params={
        "fields": "followers_count,media_count", "access_token": TOKEN}, timeout=30).json()
    media, url = [], f"{GRAPH}/{ig_id}/media"
    params = {"fields": "id,timestamp,media_type,media_product_type,like_count,comments_count",
              "access_token": TOKEN, "limit": 100}
    while url and len(media) < 600:
        j = requests.get(url, params=params, timeout=30).json()
        media += j.get("data", [])
        url = j.get("paging", {}).get("next")
        params = None
    return prof.get("followers_count", 0), media


def fetch_discovery(my_ig_id, username):
    """비소유 공개 계정(댓글만, 좋아요 None)"""
    fields = (f"business_discovery.username({username})"
              "{followers_count,media_count,media.limit(200)"
              "{timestamp,media_type,like_count,comments_count}}")
    j = requests.get(f"{GRAPH}/{my_ig_id}", params={"fields": fields, "access_token": TOKEN}, timeout=30).json()
    bd = j.get("business_discovery", {})
    return bd.get("followers_count", 0), bd.get("media", {}).get("data", [])


def fetch_media_insights(media_id):
    """소유 미디어의 도달(reach)을 노출값으로 사용 (instagram_manage_insights 권한 필요).

    reach = 게시물이 도달한 고유 계정 수. 모든 미디어 타입에서 가장 안정적으로 지원됨.
    (impressions 메트릭은 신규 API 버전에서 deprecated → reach로 통일)
    실패/미지원 시 0 반환 = 가짜값 안 넣음(왜곡 금지 원칙).
    """
    try:
        j = requests.get(f"{GRAPH}/{media_id}/insights",
                         params={"metric": "reach", "access_token": TOKEN}, timeout=20).json()
        if "error" in j:
            return 0
        for d in j.get("data", []):
            if d.get("name") == "reach":
                vals = d.get("values") or [{}]
                return int(vals[0].get("value", 0) or 0)
    except Exception:
        return 0
    return 0


def split_unread(followers):
    """{브랜드: 팔로워} → (읽힌 것, 못 읽은 브랜드 목록).

    계정 연결이 풀리면 그래프 API 가 오류 대신 빈 값을 주어 팔로워가 0(None)으로 온다.
    그걸 저장하면 0명이 실제 값처럼 보이고 심박은 성공으로 남는다(2026-12-31 밸런스랩).
    """
    ok = {b: f for b, f in followers.items() if f}
    return ok, sorted(set(followers) - set(ok))


def main():
    if not TOKEN:
        print("❌ META_ADS_TOKEN 환경변수 없음"); sys.exit(1)
    since = sys.argv[1] if len(sys.argv) > 1 else "2026-01-01"
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    sb = create_client(SUPABASE_URL, SUPABASE_KEY)

    owned = get_owned()
    print("소유 IG:", owned)
    my_ig = next(iter(owned.values()), None)

    # (date, brand, content_type) -> {posts, engagement, impressions}
    agg = defaultdict(lambda: {"posts": 0, "engagement": 0, "impressions": 0})
    followers_now = {}

    for brand, uname in USERNAMES.items():
        if uname in owned:
            foll, media = fetch_owned(owned[uname])
            is_owned = True   # 소유 계정만 per-media insights(노출) 호출 가능
        elif my_ig:
            foll, media = fetch_discovery(my_ig, uname)
            is_owned = False  # discovery(너티)는 insights 불가 → 노출 0 유지
        else:
            print(f"  ⚠ {brand}: 수집 불가 (소유계정 없음)"); followers_now[brand] = 0; continue
        followers_now[brand] = foll or 0
        cnt = 0
        impr_sum = 0
        for m in media:
            ts = (m.get("timestamp") or "")[:10]
            if not ts or ts < since or ts > today:
                continue
            ct = fmt_type(m.get("media_type"), m.get("media_product_type"))
            eng = (m.get("like_count") or 0) + (m.get("comments_count") or 0)
            # 노출(reach): 소유 계정 + 미디어 id 있을 때만 1건씩 조회
            impr = fetch_media_insights(m["id"]) if (is_owned and m.get("id")) else 0
            k = (ts, brand, ct)
            agg[k]["posts"] += 1
            agg[k]["engagement"] += eng
            agg[k]["impressions"] += impr
            impr_sum += impr
            cnt += 1
        print(f"  {brand}: 팔로워 {foll}, 기간내 게시물 {cnt}, 노출(reach) 합 {impr_sum}")

    followers_now, unread = split_unread(followers_now)
    if unread:
        print(f"  ❌ 계정을 못 읽음: {', '.join(unread)} → 저장하지 않고 심박에 실패로 남김")

    rows = []
    for (date, brand, ct), v in agg.items():
        if brand in unread:
            continue
        foll = followers_now.get(brand, 0) or 0
        # engagement 컬럼 = numeric(6,4) → 참여율(%) 저장. (좋아요+댓글)/팔로워*100, 상한 99.9999
        eng_rate = round(min(99.9999, v["engagement"] / foll * 100), 4) if foll else 0
        rows.append({
            "date": date, "brand": brand, "platform": "instagram", "content_type": ct,
            "posts": v["posts"], "impressions": v["impressions"], "clicks": 0, "ctr": 0,
            "followers": 0, "engagement": eng_rate,
        })
    # 팔로워 스냅샷: 오늘 행(브랜드별, content_type='_followers')에 기록
    for brand, foll in followers_now.items():
        rows.append({
            "date": today, "brand": brand, "platform": "instagram", "content_type": "_followers",
            "posts": 0, "impressions": 0, "clicks": 0, "ctr": 0,
            "followers": foll, "engagement": 0,
        })

    # 미디어(_followers 제외)를 실제로 1개 이상 수집했는지 → 토큰 만료/권한 문제 감지
    media_rows = [r for r in rows if r["content_type"] != "_followers"]
    print(f"\n총 {len(rows)}행 생성 (미디어 {len(media_rows)}행 + 팔로워 스냅샷 {len(followers_now)}개)")
    if DRY_RUN:
        print("[DRY_RUN] 쓰지 않음. 샘플:")
        for r in rows[:8]:
            print("  ", r)
        return

    # ★ 파괴 방지: 수집 결과가 비면(토큰 만료 등) 기존 데이터를 절대 삭제하지 않음
    if not media_rows:
        print("⚠ 수집된 인스타 미디어 0행 (토큰 만료/권한 문제 추정) → 기존 데이터 보존, 쓰기 생략")
        try:
            from heartbeat import record as hb
            hb("instagram_content", ok=False, rows=0, note="0 media collected (token?) - kept existing")
        except Exception:
            pass
        sys.exit(1)

    # 비파괴 upsert (unique=date,brand,platform,content_type). delete 안 함 → 부분 수집에도 안전
    for i in range(0, len(rows), 200):
        sb.table("content_performance").upsert(
            rows[i:i + 200], on_conflict="date,brand,platform,content_type"
        ).execute()
    print(f"✅ content_performance instagram {len(rows)}행 upsert 완료 (미디어 {len(media_rows)})")
    try:
        from heartbeat import record as hb
        if unread:
            hb("instagram_content", ok=False, note=f"계정을 못 읽음: {', '.join(unread)} (페이지 연결·권한 확인)")
        else:
            # 최신일 = 팔로워를 읽은 오늘. 마지막 게시물 날짜로 적으면 글을 안 올린 것이 「데이터 정지」로 보인다.
            hb("instagram_content", ok=True, rows=len(rows), latest_date=today)
    except Exception:
        pass


if __name__ == "__main__":
    main()
