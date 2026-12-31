# -*- coding: utf-8 -*-
"""인스타 수집기: 못 읽은 계정을 0명으로 저장하지 않는다. 실행: python -m pytest scripts/tests -q"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from sync_content_instagram import split_unread  # noqa: E402


def test_zero_or_missing_followers_is_unread():
    assert split_unread({"balancelab": 0, "ironpet": 876, "nutty": None}) == ({"ironpet": 876}, ["balancelab", "nutty"])


def test_all_read():
    assert split_unread({"ironpet": 1}) == ({"ironpet": 1}, [])
