import logging
from collections.abc import Callable
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import TypeAdapter, ValidationError
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from app.config import settings
from app.schemas import Holiday

router = APIRouter(prefix="/holidays", tags=["holidays"])
logger = logging.getLogger(__name__)
NAGER_URL = "https://nagerholidays.com/api/v4/Holidays"
holiday_list = TypeAdapter(list[Holiday])
redis_client = Redis.from_url(
    settings.redis_url, socket_connect_timeout=0.3, socket_timeout=0.3, retry=Retry(NoBackoff(), 0)
)


def get_cache() -> Redis:
    return redis_client


def get_http_get() -> Callable[..., httpx.Response]:
    return httpx.get


@router.get(
    "/{year}/{country}",
    response_model=list[Holiday],
    summary="Get public holidays",
    responses={
        404: {"description": "Country or year unavailable"},
        502: {"description": "Provider unavailable"},
    },
)
def public_holidays(
    year: Annotated[int, Path(ge=1900, le=2100)],
    country: Annotated[str, Path(pattern=r"^[A-Za-z]{2}$")],
    cache: Annotated[Redis, Depends(get_cache)],
    fetch: Annotated[Callable[..., httpx.Response], Depends(get_http_get)],
):
    country = country.upper()
    key = f"taskflow:holidays:v4:{year}:{country}"
    try:
        cached = cache.get(key)
        if cached is not None:
            return holiday_list.validate_json(cached)
    except (RedisError, ValidationError):
        logger.warning("Could not read holiday cache", exc_info=True)

    try:
        response = fetch(f"{NAGER_URL}/{country}/{year}", timeout=4)
        if response.status_code in (204, 404):
            raise HTTPException(404, "Public holidays unavailable for that country and year")
        response.raise_for_status()
        holidays = holiday_list.validate_json(response.content)
    except (httpx.HTTPError, ValidationError) as exc:
        logger.warning("Nager.Date request failed", exc_info=True)
        raise HTTPException(502, "Holiday provider unavailable") from exc

    try:
        cache.setex(
            key, settings.holiday_cache_seconds, holiday_list.dump_json(holidays, by_alias=True)
        )
    except RedisError:
        logger.warning("Could not write holiday cache", exc_info=True)

    return holidays
