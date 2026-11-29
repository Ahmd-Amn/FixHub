# FixHub

<<<<<<< HEAD
FixHub is a web app for automotive workshops. Customers can book appointments, track repairs, and buy spare parts. Workshop staff manage bookings, repair jobs, stock, and order fulfillment from a dedicated admin portal.

## Customer portal

- Request a workshop appointment and check the workshop’s response.
- Follow a vehicle’s repair status, read workshop notes, and see when it is ready for collection.
- Browse spare parts, place orders, and track payments. Checkout runs in the Stripe sandbox.
- Contact the workshop using its configured phone, WhatsApp, Instagram, Facebook, or website links.

## Workshop admin

- Review booking requests, update repair statuses, and view repair history.
- Manage spare-part listings and stock, review payments, and fulfill paid orders.
- View sales revenue by period, repair volume, and best-selling parts in Overview.
- Export workshop records to Excel, configure public contact options, and schedule Telegram repair reminders.

## Tech stack

FastAPI, SQLAlchemy, and MySQL power the backend. The web interface uses JavaScript, Bootstrap, and Tailwind CSS.
=======
Run the API with `uv run fastapi dev main.py`.

The backend follows a small MVC layout:

- `src/fixhub/models/`: SQLAlchemy models and shared declarative base
- `src/fixhub/routers/`: FastAPI routes and HTTP responses
- `src/fixhub/controllers/`: request handling logic
- `src/fixhub/database.py`: MySQL engine and session setup from `.env`
- `main.py`: FastAPI application and route registration

App tables use the `fixhub_` prefix so they can coexist with the database's
pre-existing tables. Existing records are not imported into these new tables.

Authentication uses the MySQL `fixhub_users` table, created on app startup. Set `DATABASE_URL`,
`JWT_SECRET_KEY`, and `JWT_ALGORITHM` in `.env` before starting the API.

- `POST /auth/register`: create an account with `email` and `password` (at least 8 characters)
- `POST /auth/login`: receive a bearer token valid for one hour
- `GET /auth/me`: return the current user with `Authorization: Bearer <token>`

Bookings require the bearer token. `POST /bookings` accepts a description and a future
timezone-aware `scheduled_at`. `GET /bookings` lists the user's bookings,
`GET /bookings/{id}` reads one, and `POST /bookings/{id}/cancel` cancels one.

`GET /bookings/{id}/repair-status` lets a booking owner track the repair stage.
The stage starts at `not_started` and can be advanced internally through
`diagnosing`, `in_repair`, `ready`, and `completed`. Public status updates await
a staff authorization mechanism.

Telegram notifications are sent to `TELEGRAM_CHAT_ID` for new bookings,
cancellations, and repair stage changes. Set it alongside `TELEGRAM_BOT_TOKEN`
in `.env`. Missing settings or Telegram failures are logged; saved changes remain
committed.

Spare parts inventory is staff-only. Create a normal account, then grant staff
access in MySQL with `INSERT INTO fixhub_staff_users (user_id) SELECT id FROM fixhub_users WHERE email = 'staff@example.com';`.
Staff can use `POST /parts` to add a SKU, `GET /parts` and `GET /parts/{id}` to
view stock, and `POST /parts/{id}/adjust` with a positive or negative `change`
to adjust quantity. Stock cannot fall below zero.

Orders assign stocked parts to repair bookings. Staff use `POST /orders` with a
`booking_id` and one or more `{ "part_id": 1, "quantity": 1 }` items. The stock
is reserved in the same transaction as the order. The booking owner and staff
can use `GET /orders` and `GET /orders/{id}` to view orders.
Staff can use `POST /orders/{id}/cancel` to return reserved stock once.

Staff quote an order with `POST /orders/{id}/payment` and an `amount` in minor
currency units. The booking owner calls `POST /orders/{id}/payment/checkout` to
get a Stripe Checkout URL, then checks `GET /orders/{id}/payment` for status.
Set `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_CURRENCY`, and
`PAYMENT_RETURN_URL` in `.env`. Register `POST /stripe/webhook` with Stripe for
`checkout.session.completed`, `checkout.session.async_payment_succeeded`, and
`checkout.session.async_payment_failed`. The signed webhook confirms payment.

Staff can read `GET /reports/summary` for booking, order, payment, gross paid
by currency, and inventory totals. Gross paid excludes refunds and fees.
>>>>>>> FixHub/main
