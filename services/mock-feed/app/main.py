import time
"""Mock listings feed.

Serves a fixed pool of fake part-time job listings so the graded demo never
depends on a third-party website. New listings can be injected on demand.
"""
import itertools
import logging

from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("mock-feed")

app = FastAPI(title="Mock listings feed")
Instrumentator().instrument(app).expose(app)

BASE_LISTINGS = [
    ("Cafe barista - English OK", "Daily Bean Cafe", "Mapo", 11000, "Weekend shifts, foreigners welcome."),
    ("Convenience store clerk", "Mini Mart 24", "Gangnam", 10500, "Night shifts. Korean required."),
    ("English conversation tutor", "Seoul Language Lab", "Jongno", 15000, "Chat with students. English native or fluent."),
    ("Restaurant kitchen helper", "Hanok Table", "Mapo", 10200, "Experienced only. Korean required."),
    ("Library assistant", "City Library", "Seodaemun", 10100, "Weekday afternoons. Foreigner friendly."),
    ("Delivery packer", "FastBox Logistics", "Songpa", 12000, "Warehouse work, early morning."),
    ("Hotel front desk (English)", "Riverside Hotel", "Yongsan", 11500, "English and basic Korean."),
    ("PC cafe staff", "Level Up PC", "Gwanak", 9800, "Evening shifts."),
    ("Event staff - international fair", "Expo Services", "Gangnam", 13000, "Weekend event, English helpful."),
    ("Bakery counter assistant", "Morning Loaf", "Mapo", 10300, "Early shifts. No experience needed."),
    ("카페 홀서빙 아르바이트", "성수 브루어리", "Seongdong", 11000, "유학생 가능 (D-2 시간제취업 허가 지원). 주말 근무."),
    ("물류센터 포장 알바", "한강물류", "Gimpo", 12500, "외국인 가능, 단 한국어 능통자만 지원."),
    # --- realistic mix for international students (2026 minimum wage: 10,320 KRW/hour) ---
    ("Campus cafe staff (English menu)", "Gachon Coffee Lab", "Seongnam Sujeong-gu", 10500, "Near Gachon University. Weekday afternoons, foreigners welcome."),
    ("편의점 야간 알바", "복정 편의점", "Seongnam Sujeong-gu", 10320, "야간 근무. 한국어 필수."),
    ("영어 회화 보조강사", "키즈잉글리시 분당", "Seongnam Bundang-gu", 16000, "영어 원어민 또는 유창자. 외국인 환영."),
    ("Airport shop assistant", "Incheon Travel Retail", "Incheon Jung-gu", 13000, "International customers. English or Chinese, basic Korean."),
    ("식당 홀서빙", "명동 칼국수", "Jung-gu Myeongdong", 10500, "외국인 손님이 많아요. 영어 가능자 우대."),
    ("Hostel reception (night)", "Hongdae Guesthouse", "Mapo Hongdae", 11000, "Guests from abroad. English needed, international students welcome."),
    ("택배 분류 알바", "남부 물류센터", "Gunpo", 13500, "외국인 가능, 초보 가능. 체력이 필요해요."),
    ("Document helper (Mongolian/Korean)", "Global Center Seoul", "Jongno", 15000, "Help foreign residents with forms. Fluent Korean required."),
    ("학원 채점 알바", "대치 수학학원", "Gangnam Daechi", 11000, "경력자 우대. 한국어 능통."),
    ("Bubble tea maker", "Tea Story Konkuk", "Gwangjin", 9500, "Foreigners welcome! Fun team."),
    ("Event staff - K-pop concert", "Star Events", "Songpa Jamsil", 14000, "One-day job. English helpful for international fans."),
    ("Office data entry", "Hanbit Trading", "Guro", 10800, "Excel skills. Korean documents."),
    ("유학생 통역 도우미", "외국인 지원센터", "Jung-gu", 12000, "유학생 우대 (D-2 시간제취업 가능). 영어 또는 중국어."),
    ("Kitchen helper", "Itaewon Burger Co.", "Yongsan Itaewon", 10500, "English-speaking kitchen. No Korean needed."),
    ("Weekend barista", "Pangyo Roasters", "Seongnam Bundang-gu", 10320, "Weekend shifts, latte art training."),
    ("Campus library assistant", "University Library", "Seongnam Sujeong-gu", 10320, "On-campus job for students. International students welcome."),
    ("Korean class assistant", "Hangeul Academy", "Seodaemun Sinchon", 13000, "Assist the teacher in classes for 외국인. 한국어 능통 required."),
]

# New listings handed out by POST /inject, in turn. Every one passes the default
# filters, so each injection during the demo produces a Telegram alert.
INJECT_TEMPLATES = [
    ("Cafe barista - English OK (new)", "Demo Cafe", "Mapo", 12000, "Injected listing for the demo. Foreigners welcome."),
    ("유학생 카페 알바 (주말)", "복정 브런치카페", "Seongnam Sujeong-gu", 11000, "유학생 가능 (D-2). 가천대 근처, 주말 근무."),
    ("English winter camp assistant", "Seoul Kids Camp", "Seocho", 15000, "Two-week camp. Fluent English, foreigners welcome."),
    ("Hotel breakfast staff", "Namsan Hotel", "Jung-gu", 11500, "International guests. English required, basic Korean is fine."),
    ("편의점 주말 알바 (외국인 가능)", "태평 편의점", "Seongnam Sujeong-gu", 10500, "외국인 가능, 기본 한국어만 있으면 돼요."),
]

_pool = [
    {
        "id": f"mock-{i:03d}",
        "source": "mock-feed",
        "title": t,
        "company": c,
        "location": loc,
        "hourly_wage": w,
        "url": f"http://mock-feed:8000/jobs/mock-{i:03d}",
        "description": d,
    }
    for i, (t, c, loc, w, d) in enumerate(BASE_LISTINGS, start=1)
]
_injected: list[dict] = []
_counter = itertools.count(1)


class InjectRequest(BaseModel):
    """Any field left out is taken from the next template in INJECT_TEMPLATES."""
    title: str | None = None
    company: str | None = None
    location: str | None = None
    hourly_wage: int | None = None
    description: str | None = None


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/listings")
def listings():
    return _pool + _injected


@app.post("/inject")
def inject(req: InjectRequest | None = None):
    req = req or InjectRequest()
    k = next(_counter)
    n = f"{int(time.time())}-{k}"
    t, c, loc, w, d = INJECT_TEMPLATES[(k - 1) % len(INJECT_TEMPLATES)]
    item = {
        "id": f"mock-inject-{n}",
        "source": "mock-feed",
        "title": req.title or t,
        "company": req.company or c,
        "location": req.location or loc,
        "hourly_wage": req.hourly_wage if req.hourly_wage is not None else w,
        "url": f"http://mock-feed:8000/jobs/mock-inject-{n}",
        "description": req.description or d,
    }
    _injected.append(item)
    log.info("injected listing %s", item["id"])
    return item


@app.post("/reset")
def reset():
    _injected.clear()
    return {"injected": 0}
