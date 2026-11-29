from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from app.routers import auth, bookings, dashboards, inventory, notifications, orders, payments, repairs, reports, workshop_contact


app = FastAPI(title="FixHub API", version="1.0")
app.include_router(auth.router)
app.include_router(dashboards.router)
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
class CachedStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=3600"
        return response


app.mount("/static", CachedStaticFiles(directory=static_dir), name="static")


def public_page(path):
    # These files are identical for every visitor. Account data comes from authenticated APIs.
    return FileResponse(static_dir / path, headers={"Vercel-CDN-Cache-Control": "public, s-maxage=300"})


@app.get("/customer", include_in_schema=False)
def customer_home():
    return public_page("customer/index.html")


@app.get("/workspace", include_in_schema=False)
@app.get("/customer/bookings", include_in_schema=False)
def customer_workspace():
    return public_page("customer/bookings.html")



@app.get("/customer/dashboard", include_in_schema=False)
@app.get("/customer/repairs", include_in_schema=False)
@app.get("/customer/spare-parts", include_in_schema=False)
@app.get("/customer/cart", include_in_schema=False)
@app.get("/customer/orders", include_in_schema=False)
@app.get("/customer/payments", include_in_schema=False)
@app.get("/customer/profile", include_in_schema=False)
def customer_portal():
    return public_page("customer/portal.html")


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
    return public_page("admin/index.html")


@app.get("/regAdmin", dependencies=[Depends(auth.require_owner)], include_in_schema=False)
def owner_registration_page():
    return FileResponse(
        static_dir.parent / "pages" / "register-admin.html",
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )
