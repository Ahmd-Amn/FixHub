from datetime import date, datetime, time
from decimal import Decimal
from io import BytesIO

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func, select

from app.routers.auth import Db, User
from app.routers.bookings import Admin, Booking
from app.routers.inventory import InventoryLog, SparePart
from app.routers.orders import Order, OrderItem
from app.routers.payments import WORKSHOP_TIME, Payment
from app.routers.repairs import Repair, RepairUpdate

router = APIRouter(prefix="/api/admin", tags=["reports"])
EXCEL_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/report.xlsx")
def export_report(db: Db, admin: Admin):
    from xlsxwriter import Workbook

    created = datetime.now(WORKSHOP_TIME)
    data = BytesIO()
    with Workbook(data, {"constant_memory": True, "strings_to_formulas": False, "strings_to_urls": False}) as book:
        summary = book.add_worksheet("Summary")
        header = book.add_format({"bold": True, "bg_color": "#214B38", "font_color": "#FFFFFF"})
        title = book.add_format({"bold": True, "font_size": 20, "font_color": "#214B38", "valign": "vcenter"})
        subtitle = book.add_format({"font_color": "#526459", "valign": "vcenter"})
        label = book.add_format({"bold": True, "font_color": "#214B38", "bg_color": "#EDF4EF"})
        metric = book.add_format({"bold": True, "font_size": 18, "font_color": "#214B38", "bg_color": "#EDF4EF",
                                  "num_format": '"RM" #,##0.00'})
        count_style = book.add_format({"bold": True, "font_size": 18, "font_color": "#214B38", "bg_color": "#EDF4EF",
                                       "num_format": "#,##0"})
        band = book.add_format({"bg_color": "#F3F7F4"})
        wrapped = book.add_format({"text_wrap": True, "valign": "top"})
        header_row = 3
        formats = {
            datetime: book.add_format({"num_format": "yyyy-mm-dd hh:mm:ss"}),
            date: book.add_format({"num_format": "yyyy-mm-dd"}),
            time: book.add_format({"num_format": "hh:mm"}),
            Decimal: book.add_format({"num_format": '"RM" #,##0.00'}),
        }

        def sheet(name, headings, rows):
            tab = book.add_worksheet(name)
            tab.hide_gridlines(2)
            tab.set_row(0, 31)
            tab.merge_range(0, 0, 0, len(headings) - 1, name, title)
            tab.write_url(1, 0, "internal:Summary!A1", string="Back to summary")
            tab.set_row(header_row, 23)
            tab.write_row(header_row, 0, headings, header)
            tab.freeze_panes(header_row + 1, 1)
            widths = [max(12, len(heading) + 2) for heading in headings]
            count = 0
            for count, row in enumerate(rows, 1):
                if header_row + count >= 1_048_576:
                    raise HTTPException(413, f"The {name} sheet exceeds Excel’s row limit.")
                for col, value in enumerate(row):
                    if value is None:
                        continue
                    if headings[col].endswith(" ID"):
                        value = str(value)
                    style = wrapped if headings[col].endswith(("note", "description", "Note", "Description")) else formats.get(type(value))
                    tab.write(header_row + count, col, value, style)
                    widths[col] = min(48, max(widths[col], len(str(value)) + 2))
            for col, width in enumerate(widths):
                tab.set_column(col, col, width)
            tab.autofilter(header_row, 0, header_row + count, len(headings) - 1)
            if count:
                tab.conditional_format(header_row + 1, 0, header_row + count, len(headings) - 1, {
                    "type": "formula", "criteria": "=MOD(ROW(),2)=1", "format": band,
                })
            return count

        exports = [
            ("Bookings", ("Booking ID", "Customer ID", "Customer name", "Customer phone", "Brand", "Model", "Plate",
                          "Appointment date", "Appointment time (MYT)", "Status", "Problem description", "Admin note"),
             select(Booking.id, Booking.customer_id, User.name, User.phone_number, Booking.car_brand, Booking.car_model,
                    Booking.plate_number, Booking.appointment_date, Booking.appointment_time, Booking.booking_status,
                    Booking.problem_description, Booking.admin_note).join(User, User.id == Booking.customer_id)),
            ("Repairs", ("Repair ID", "Booking ID", "Status", "Progress %", "Repair note", "Updated by ID", "Last updated"),
             select(Repair.id, Repair.booking_id, Repair.repair_status, Repair.progress_percentage, Repair.repair_notes,
                    Repair.last_updated_by, Repair.last_updated_at)),
            ("Repair history", ("Update ID", "Repair ID", "Updated by ID", "Previous status", "New status", "Progress %", "Note", "Updated at"),
             select(RepairUpdate.id, RepairUpdate.repair_id, RepairUpdate.updated_by, RepairUpdate.old_status,
                    RepairUpdate.new_status, RepairUpdate.progress_percentage, RepairUpdate.note, RepairUpdate.created_at)),
            ("Inventory", ("Part ID", "Name", "Category", "Description", "Unit price (MYR)", "Stock quantity", "Active", "Image URL"),
             select(SparePart.id, SparePart.name, SparePart.category, SparePart.description, SparePart.price, SparePart.stock_quantity,
                    SparePart.active, SparePart.image_url)),
            ("Stock history", ("Change ID", "Part ID", "Changed by ID", "Action", "Previous quantity", "New quantity", "Changed at"),
             select(InventoryLog.id, InventoryLog.spare_part_id, InventoryLog.changed_by, InventoryLog.action,
                    InventoryLog.old_quantity, InventoryLog.new_quantity, InventoryLog.created_at)),
            ("Orders", ("Order ID", "Customer ID", "Status", "Order total (MYR)", "Created at"),
             select(Order.id, Order.customer_id, Order.order_status, Order.total_price, Order.created_at)),
            ("Order items", ("Order item ID", "Order ID", "Part ID", "Name at purchase", "Quantity", "Unit price (MYR)", "Subtotal (MYR)"),
             select(OrderItem.id, OrderItem.order_id, OrderItem.spare_part_id, OrderItem.name, OrderItem.quantity,
                    OrderItem.price, OrderItem.subtotal)),
            ("Payments", ("Order ID", "Status", "Order total (MYR)", "Created at (UTC)", "Paid at (UTC)"),
             select(Payment.order_id, Payment.status, Order.total_price, Payment.created_at, Payment.paid_at)
             .join(Order, Order.id == Payment.order_id)),
        ]
        counts = {}
        for name, headings, query in exports:
            rows = db.execute(query.order_by(query.selected_columns[0]).execution_options(yield_per=1000))
            counts[name] = sheet(name, headings, rows)
        paid_sales = db.scalar(select(func.sum(Order.total_price)).join(Payment, Payment.order_id == Order.id)
                               .where(Payment.status == "paid")) or Decimal("0.00")
        summary.hide_gridlines(2)
        summary.set_column(0, 8, 11)
        summary.set_row(0, 34)
        summary.merge_range("A1:I1", "FixHub workshop report", title)
        summary.merge_range("A2:I2", created.strftime("All records · Exported %d %b %Y at %H:%M MYT"), subtitle)
        for cell, text in (("A4:C4", "Paid sales revenue"), ("D4:F4", "Bookings"), ("G4:I4", "Repairs")):
            summary.merge_range(cell, text, label)
        summary.set_row(4, 32)
        summary.merge_range("A5:C5", paid_sales, metric)
        summary.merge_range("D5:F5", counts["Bookings"], count_style)
        summary.merge_range("G5:I5", counts["Repairs"], count_style)
        summary.merge_range("A7:D7", "Workshop operations", header)
        summary.merge_range("F7:I7", "Inventory and sales", header)
        for row, (operations, sales) in enumerate(zip(
            ("Bookings", "Repairs", "Repair history", "Payments"),
            ("Inventory", "Stock history", "Orders", "Order items"), strict=True,
        ), 7):
            summary.set_row(row, 22)
            for col, name in ((0, operations), (5, sales)):
                summary.merge_range(row, col, row, col + 2, "")
                summary.write_url(row, col, f"internal:'{name}'!A1", string=name)
                summary.write_number(row, col + 3, counts[name])

    filename = f"fixhub-report-{created:%Y-%m-%d}.xlsx"
    return Response(data.getvalue(), media_type=EXCEL_TYPE, headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store",
    })
