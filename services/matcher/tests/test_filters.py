from app.filters import matches

CFG = {
    "include_any": ["english", "외국인"],
    "exclude": ["experienced only"],
    "regions": [],
    "min_hourly_wage": 10000,
}


def job(**kw):
    base = {"title": "Cafe barista - English OK", "company": "Daily Bean",
            "description": "Weekend shifts.", "location": "Mapo", "hourly_wage": 11000}
    base.update(kw)
    return base


def test_matches_keyword_and_wage():
    assert matches(job(), CFG)


def test_rejects_when_no_include_keyword():
    assert not matches(job(title="Delivery packer", description="Early shifts."), CFG)


def test_rejects_excluded_keyword():
    assert not matches(job(description="Experienced only."), CFG)


def test_rejects_low_wage():
    assert not matches(job(hourly_wage=9000), CFG)


def test_missing_wage_is_allowed():
    assert matches(job(hourly_wage=None), CFG)


def test_region_filter():
    cfg = {**CFG, "regions": ["gangnam"]}
    assert not matches(job(location="Mapo"), cfg)
    assert matches(job(location="Gangnam"), cfg)


def test_korean_keyword():
    assert matches(job(title="카페 알바", description="외국인 환영"), CFG)


# --- match reasons and the default (international-student) configuration ---
import json
import pathlib
import re

from app.filters import match_reasons


def default_cfg():
    """Read the default filter config straight from db/init.sql, so the test
    fails if someone breaks the defaults the cluster actually starts with."""
    sql = (pathlib.Path(__file__).resolve().parents[3] / "db" / "init.sql").read_text(encoding="utf-8")
    raw = re.search(r"VALUES \(\s*1,\s*'(\{.*?\})'", sql, re.S).group(1)
    return json.loads(raw)


def test_reasons_list_matched_keywords():
    assert match_reasons(job(description="외국인 환영"), CFG) == ["english", "외국인"]


def test_reasons_none_when_filtered_out():
    assert match_reasons(job(hourly_wage=9000), CFG) is None


def test_default_accepts_d2_student_job():
    cfg = default_cfg()
    j = job(title="카페 홀서빙 아르바이트", description="유학생 가능 (D-2 시간제취업 허가 지원)")
    assert set(match_reasons(j, cfg)) == {"유학생", "d-2"}


def test_default_rejects_fluent_korean_requirement():
    cfg = default_cfg()
    assert not matches(job(title="물류센터 포장 알바", description="외국인 가능, 단 한국어 능통자만 지원."), cfg)
    assert not matches(job(title="Store clerk", description="Foreigners welcome. Korean required."), cfg)


def test_default_accepts_english_job():
    assert matches(job(title="English conversation tutor", hourly_wage=15000), default_cfg())


def test_default_rejects_below_minimum_wage():
    """2026 legal minimum wage is 10,320 KRW/hour: 'foreigners welcome' is not enough."""
    cfg = default_cfg()
    assert cfg["min_hourly_wage"] == 10320
    assert not matches(job(title="Bubble tea maker", description="Foreigners welcome!", hourly_wage=9500), cfg)
    assert matches(job(title="Campus library assistant", description="International students welcome.", hourly_wage=10320), cfg)
