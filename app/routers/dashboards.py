from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from app.routers import auth, bookings, inventory, orders, repairs

router = APIRouter(prefix="/api", tags=["dashboards"])


class CustomerDashboard(BaseModel):
    user: auth.Profile
    bookings: list[bookings.BookingView] | None
    repairs: list[repairs.CustomerRepairView] | None
    orders: list[orders.OrderView] | None


class AdminOverview(BaseModel):
    user: auth.Profile
    bookings: list[bookings.AdminBookingView] | None
    repairs: list[repairs.RepairView] | None
    orders: list[orders.OrderView] | None
    parts: list[inventory.PartView] | None


def load_section(db, user, load, view):
    try:
        return [view.model_validate(row) for row in load(db, user)]
    except SQLAlchemyError:
        db.rollback()
        return None


@router.get("/customer/dashboard", response_model=CustomerDashboard)
def customer_dashboard(db: auth.Db, user: bookings.Customer):
    return CustomerDashboard(
        user=auth.Profile.model_validate(user),
        bookings=load_section(db, user, bookings.list_own_bookings, bookings.BookingView),
        repairs=load_section(db, user, repairs.my_repairs, repairs.CustomerRepairView),
        orders=load_section(db, user, orders.list_own_orders, orders.OrderView),
    )


@router.get("/admin/overview", response_model=AdminOverview)
def admin_overview(db: auth.Db, user: bookings.Admin):
    return AdminOverview(
        user=auth.Profile.model_validate(user),
        bookings=load_section(db, user, bookings.list_bookings, bookings.AdminBookingView),
        repairs=load_section(db, user, repairs.list_repairs, repairs.RepairView),
        orders=load_section(db, user, orders.list_orders, orders.OrderView),
        parts=load_section(db, user, inventory.list_inventory, inventory.PartView),
    )
