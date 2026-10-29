"""REST API: view matches and edit the filters used by the matcher."""
import json
import logging

from fastapi import FastAPI, HTTPException
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel, Field

from app import db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("api")

app = FastAPI(title="Job alert API")
Instrumentator().instrument(app).expose(app)


class Filters(BaseModel):
    include_any: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)
    regions: list[str] = Field(default_factory=list)
    min_hourly_wage: int = Field(default=0, ge=0)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    try:
        db.ping()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {"status": "ready"}


@app.get("/matches")
def list_matches(limit: int = 20):
    limit = max(1, min(limit, 100))
    with db.cursor() as cur:
        cur.execute(
            """SELECT l.id, l.title, l.company, l.location, l.hourly_wage, l.url,
                      m.notified, m.matched_at
               FROM matches m JOIN listings l ON l.id = m.listing_id
               ORDER BY m.matched_at DESC LIMIT %s""",
            (limit,),
        )
        return cur.fetchall()


@app.get("/stats")
def stats():
    with db.cursor() as cur:
        cur.execute(
            """SELECT (SELECT count(*) FROM listings) AS listings,
                      (SELECT count(*) FROM matches) AS matches,
                      (SELECT count(*) FROM matches WHERE notified) AS notified"""
        )
        return cur.fetchone()


@app.get("/filters", response_model=Filters)
def get_filters():
    with db.cursor() as cur:
        cur.execute("SELECT config FROM filters WHERE id = 1")
        return cur.fetchone()["config"]


@app.put("/filters", response_model=Filters)
def put_filters(new: Filters):
    with db.cursor() as cur:
        cur.execute(
            "UPDATE filters SET config = %s::jsonb WHERE id = 1",
            (json.dumps(new.model_dump()),),
        )
    log.info("filters updated")
    return new
