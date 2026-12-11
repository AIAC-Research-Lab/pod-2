"""Homepage API routes."""

from fastapi import APIRouter, Query

from api.schemas import HomeResponse
from backend.home_services import get_homepage_data, search_home_destination

router = APIRouter(tags=["home"])


@router.get("/home", response_model=HomeResponse)
def get_home() -> dict:
    return get_homepage_data()


@router.get("/home/destinations/search")
def search_home(query: str = Query(min_length=1, max_length=160)) -> dict:
    return search_home_destination(query)
