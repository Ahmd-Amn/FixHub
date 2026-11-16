from contextlib import asynccontextmanager

from fastapi import FastAPI
from fixhub.database import engine
from fixhub.models import Base
from fixhub.models import user  # noqa: F401
from fixhub.models import booking  # noqa: F401
from fixhub.models import repair_status  # noqa: F401
from fixhub.models import part  # noqa: F401
from fixhub.models import staff_user  # noqa: F401
from fixhub.models import order  # noqa: F401
from fixhub.models import payment  # noqa: F401
from fixhub.routers.auth import router as auth_router
from fixhub.routers.booking import router as booking_router
from fixhub.routers.repair_status import router as repair_status_router
from fixhub.routers.inventory import router as inventory_router
from fixhub.routers.order import router as order_router
from fixhub.routers.payment import router as payment_router
from fixhub.routers.report import router as report_router
from fixhub.routers.home import router

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(lifespan=lifespan)
app.include_router(router)
app.include_router(auth_router)
app.include_router(booking_router)
app.include_router(repair_status_router)
app.include_router(inventory_router)
app.include_router(order_router)
app.include_router(payment_router)
app.include_router(report_router)
