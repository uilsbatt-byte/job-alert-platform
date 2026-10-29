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
