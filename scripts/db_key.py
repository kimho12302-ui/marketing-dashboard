"""대시보드 DB 키를 한 곳에서 고른다. 키 값은 저장소에 적지 않는다.

2026-12-31: 익명 키가 이 공개 저장소의 스크립트마다 적혀 있어 여기로 모으고 지웠다.
찾는 순서
  1) 환경변수 SUPABASE_SERVICE_ROLE_KEY (GitHub Actions 는 같은 이름의 시크릿), 그다음 SUPABASE_KEY
  2) 옆 폴더 ppmi-dashboard-v2/.env.local (회사 PC). 다른 위치면 환경변수 PPMI_DASHBOARD_ENV 로 알린다
.env.local 에 서버 전용 키가 아직 없으면 익명 키를 쓴다. 익명 권한을 회수하기 전까지만 두는 예비다.
키가 없으면 빈 값을 주고 경고한다. import 만 하는 테스트는 돌고, DB 에 붙는 순간 오류로 멈춘다.
"""
import os
import sys
from pathlib import Path

ENV_LOCAL = Path(os.environ.get("PPMI_DASHBOARD_ENV")
                 or Path(__file__).resolve().parents[2] / "ppmi-dashboard-v2" / ".env.local")


def _from_env_local():
    try:
        lines = ENV_LOCAL.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return ""
    vals = {}
    for line in lines:
        name, sep, value = line.partition("=")
        if sep:
            vals[name.strip()] = value.strip().strip("\"'")
    return vals.get("SUPABASE_SERVICE_ROLE_KEY") or vals.get("NEXT_PUBLIC_SUPABASE_ANON_KEY") or ""


def load_db_key():
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_KEY") or _from_env_local()
    if not key:
        print(f"DB 키 없음: 환경변수 SUPABASE_SERVICE_ROLE_KEY 또는 {ENV_LOCAL} 이 필요합니다", file=sys.stderr)
    return key.strip()


def rest_headers(key):
    """REST 헤더. 옛 키(JWT)는 Authorization 도 필요하고, 새 키(sb_secret_...)는 apikey 에만 넣는다."""
    headers = {"apikey": key}
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"
    return headers


DB_KEY = load_db_key()
