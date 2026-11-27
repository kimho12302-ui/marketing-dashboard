"""네이버 검색광고 창구 수집기(옛 입구). 공용 channel_collect.py 의 naver 채널을 부른다.

    python scripts/naver_sa_collect.py [START END]   ==   python scripts/channel_collect.py naver [START END]
"""
import sys

from channel_collect import main

if __name__ == "__main__":
    sys.exit(main(["naver", *sys.argv[1:]]))
