<<<<<<< HEAD
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from app.routers import auth, bookings, inventory, notifications, orders, payments, repairs, reports, workshop_contact


app = FastAPI(title="FixHub API", version="1.0")
app.include_router(auth.router)
app.include_router(bookings.router)
app.include_router(repairs.router)
app.include_router(inventory.router)
app.include_router(orders.router)
app.include_router(payments.router)
app.include_router(notifications.router)
app.include_router(workshop_contact.router)
app.include_router(reports.router)


@app.get("/", include_in_schema=False)
def read_root(request: Request):
    query = request.url.query
    return RedirectResponse(f"/customer?{query}" if query else "/customer")


static_dir = Path(__file__).resolve().parent / "app" / "static"
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/customer", include_in_schema=False)
def customer_home():
    return FileResponse(static_dir / "customer" / "index.html")


@app.get("/workspace", include_in_schema=False)
@app.get("/customer/bookings", include_in_schema=False)
def customer_workspace():
    return FileResponse(static_dir / "customer" / "bookings.html")



@app.get("/customer/repairs", include_in_schema=False)
@app.get("/customer/spare-parts", include_in_schema=False)
@app.get("/customer/orders", include_in_schema=False)
@app.get("/customer/payments", include_in_schema=False)
@app.get("/customer/profile", include_in_schema=False)
def customer_portal():
    return FileResponse(static_dir / "customer" / "portal.html")


@app.get("/admin", include_in_schema=False)
@app.get("/admin/overview", include_in_schema=False)
@app.get("/admin/bookings", include_in_schema=False)
@app.get("/admin/repairs", include_in_schema=False)
@app.get("/admin/inventory", include_in_schema=False)
@app.get("/admin/inventory/stock-history", include_in_schema=False)
@app.get("/admin/orders", include_in_schema=False)
@app.get("/admin/payments", include_in_schema=False)
@app.get("/admin/notifications", include_in_schema=False)
@app.get("/admin/workshop-contact", include_in_schema=False)
def admin_portal():
    return FileResponse(static_dir / "admin" / "index.html")


@app.get("/regAdmin", dependencies=[Depends(auth.require_owner)], include_in_schema=False)
def owner_registration_page():
    return FileResponse(
        static_dir.parent / "pages" / "register-admin.html",
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )
=======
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
>>>>>>> FixHub/main
