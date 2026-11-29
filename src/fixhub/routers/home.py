from fastapi import APIRouter

from fixhub.controllers.home import home

router = APIRouter()
router.add_api_route("/", home, methods=["GET"])
