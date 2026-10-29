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
    title: str = "Cafe barista - English OK (new)"
    company: str = "Demo Cafe"
    location: str = "Mapo"
    hourly_wage: int = 12000
    description: str = "Injected listing for the demo. Foreigners welcome."


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/listings")
def listings():
    return _pool + _injected


@app.post("/inject")
def inject(req: InjectRequest | None = None):
    req = req or InjectRequest()
    n = f"{int(time.time())}-{next(_counter)}"
    item = {
        "id": f"mock-inject-{n}",
        "source": "mock-feed",
        "title": req.title,
        "company": req.company,
        "location": req.location,
        "hourly_wage": req.hourly_wage,
        "url": f"http://mock-feed:8000/jobs/mock-inject-{n}",
        "description": req.description,
    }
    _injected.append(item)
    log.info("injected listing %s", item["id"])
    return item


@app.post("/reset")
def reset():
    _injected.clear()
    return {"injected": 0}
