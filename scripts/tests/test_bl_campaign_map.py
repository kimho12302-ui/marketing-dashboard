# -*- coding: utf-8 -*-
"""밸런스랩 계정 캠페인 → 브랜드 규칙 시험. 실행: python -m pytest scripts/tests -q"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from bl_campaign_map import classify  # noqa: E402


@pytest.mark.parametrize("name, expected", [
    # 2026-12-31 까지 밸런스랩 광고비에서 빠지던 셋
    ("S99.벌크", ("balancelab", None)),
    ("P10.메디넥스", ("balancelab", None)),
    ("S10.메디넥스", ("balancelab", None)),
    # 그대로여야 하는 것
    ("99.브랜드", ("balancelab", None)),
    ("P01.밸런스랩_큐모발검사", ("balancelab", "큐모발검사")),
    ("P03T.음식물과민증_탐색시험", ("balancelab", "큐음식물과민증검사")),
    ("S99.사입_벌크", ("saip", None)),
    ("2023_아이언펫", ("ironpet", None)),
    ("와이에스환경기술연구소", (None, None)),
    ("한국반려동물안전인증센터", (None, None)),
    ("수은세상", (None, None)),
    # 모르는 이름은 밸런스랩으로 밀지 않는다
    ("S98.새캠페인", (None, None)),
])
def test_classify(name, expected):
    assert classify(name) == expected
