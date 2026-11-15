from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from app.routers import admin, auth, customer, payment, webhook

app = FastAPI(title="FixHub API", version="1.0")

# Mount Static Files
app.mount("/static", StaticFiles(directory="app/static"), name="static")

# Include Routers
app.include_router(auth.router)
app.include_router(customer.router)
app.include_router(admin.router)
app.include_router(payment.router)
app.include_router(webhook.router)


@app.get("/")
def read_root():
  return {"message": "Selamat datang ke FixHub API!"}