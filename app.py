import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

app = FastAPI(title="HomeFix — Home Service Booking API")

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "homefix.db"
STATIC_DIR = BASE_DIR / "static"

SERVICES = [
    {"id": "plumb-leak", "category": "Plumber", "name": "Pipe Leak & Tap Repair", "price": 399, "duration": "45 min"},
    {"id": "plumb-drain", "category": "Plumber", "name": "Drain & Sink Unclogging", "price": 549, "duration": "60 min"},
    {"id": "elec-fan", "category": "Electrician", "name": "Ceiling Fan / Light Install", "price": 299, "duration": "45 min"},
    {"id": "elec-mcb", "category": "Electrician", "name": "Switchboard & MCB Repair", "price": 499, "duration": "60 min"},
    {"id": "ac-service", "category": "AC Repair", "name": "Foam-Jet AC Service", "price": 699, "duration": "75 min"},
    {"id": "ac-gas", "category": "AC Repair", "name": "AC Gas Refill & Checkup", "price": 2499, "duration": "90 min"},
]

SERVICE_MAP = {s["id"]: s for s in SERVICES}
VALID_STATUSES = ["Booked", "Assigned", "In Progress", "Completed", "Cancelled"]


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS bookings (
                id TEXT PRIMARY KEY,
                customer_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                address TEXT NOT NULL,
                service_id TEXT NOT NULL,
                service_name TEXT NOT NULL,
                category TEXT NOT NULL,
                price INTEGER NOT NULL,
                preferred_date TEXT NOT NULL,
                time_slot TEXT NOT NULL,
                notes TEXT,
                status TEXT NOT NULL DEFAULT 'Booked',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


init_db()


class BookingCreate(BaseModel):
    customer_name: str = Field(..., min_length=2, max_length=100)
    phone: str = Field(..., min_length=8, max_length=20)
    address: str = Field(..., min_length=5, max_length=250)
    service_id: str
    preferred_date: str
    time_slot: str
    notes: Optional[str] = ""


class StatusUpdate(BaseModel):
    status: str


@app.get("/api/services")
def list_services(category: Optional[str] = None):
    if category and category != "All":
        return [s for s in SERVICES if s["category"].lower() == category.lower()]
    return SERVICES


@app.get("/api/bookings")
def list_bookings(status: Optional[str] = None):
    with get_conn() as conn:
        if status and status != "All":
            rows = conn.execute(
                "SELECT * FROM bookings WHERE status = ? ORDER BY created_at DESC",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM bookings ORDER BY created_at DESC"
            ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/bookings", status_code=201)
def create_booking(payload: BookingCreate):
    service = SERVICE_MAP.get(payload.service_id)
    if not service:
        raise HTTPException(status_code=404, detail="Selected service package not found.")

    booking_id = "HF-" + uuid.uuid4().hex[:6].upper()
    now = datetime.utcnow().isoformat() + "Z"

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO bookings (
                id, customer_name, phone, address, service_id,
                service_name, category, price, preferred_date,
                time_slot, notes, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Booked', ?)
            """,
            (
                booking_id,
                payload.customer_name.strip(),
                payload.phone.strip(),
                payload.address.strip(),
                service["id"],
                service["name"],
                service["category"],
                service["price"],
                payload.preferred_date,
                payload.time_slot,
                (payload.notes or "").strip(),
                now,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()

    return dict(row)


@app.patch("/api/bookings/{booking_id}/status")
def update_status(booking_id: str, payload: StatusUpdate):
    if payload.status not in VALID_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid status. Choose from {VALID_STATUSES}")

    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE bookings SET status = ? WHERE id = ?",
            (payload.status, booking_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Booking not found.")
        row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()

    return dict(row)


@app.delete("/api/bookings/{booking_id}")
def delete_booking(booking_id: str):
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Booking not found.")
    return {"deleted": booking_id}


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def serve_home():
    return FileResponse(STATIC_DIR / "index.html")