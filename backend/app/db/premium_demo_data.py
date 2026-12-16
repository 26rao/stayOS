"""Deterministic synthetic operations data for the fictional Banyan demo."""

from __future__ import annotations

import random
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.modules.analytics.models import Feedback
from app.modules.automation.models import Notification
from app.modules.billing.models import Invoice, InvoiceLine, Payment
from app.modules.operations.models import CATEGORY_TO_DEPARTMENT, ServiceRequest, StaffTask
from app.modules.operations.service import PRIORITY_SLA_MINUTES
from app.modules.orders.models import Order, OrderItem
from app.modules.reservations.models import Guest, Reservation
from app.modules.stays.models import Stay

RANDOM_SEED = 20261216
DEMO_TIMEZONE = ZoneInfo("Asia/Kolkata")
GUEST_COUNT = 80
BOOKINGS = {"checked_out": 84, "checked_in": 6, "confirmed": 30}
ROOM_NUMBERS = [str(number) for number in (*range(101, 107), *range(201, 207))]
CATEGORIES = (
    ("towels", "Bring two extra bath towels"),
    ("cleaning", "Refresh the room after breakfast"),
    ("amenities", "Replace the water and toiletries"),
    ("hvac", "Inspect the air conditioner"),
    ("plumbing", "Check a slow bathroom drain"),
    ("electrical", "Check the bedside lamp"),
)
FIRST_NAMES = ("Aanya", "Amir", "Dev", "Diya", "Ira", "Kabir", "Leela", "Maya", "Neel", "Riya")
LAST_NAMES = ("Bose", "Das", "Iyer", "Kapoor", "Menon", "Rao", "Sen", "Shah")

# Each menu entry has a recipe ingredient reserved by the normal order service.
MENU = (
    ("Masala Chai & Filter Coffee Combo", 18000, "Filter Coffee Beans"),
    ("Club Sandwich", 32000, "Bread Loaves"),
    ("Vegetable Biryani", 45000, "Basmati Rice"),
    ("Cardamom Chai", 14000, "Assam Tea"),
    ("Banyan Cold Brew", 21000, "Coffee Concentrate"),
    ("Fresh Lime Soda", 15000, "Limes"),
    ("Mango Lassi", 19000, "Yogurt"),
    ("Seasonal Fruit Bowl", 26000, "Seasonal Fruit"),
    ("Banana Bread", 21000, "Bananas"),
    ("Eggs on Sourdough", 32000, "Eggs"),
    ("Coconut Granola", 28000, "Rolled Oats"),
    ("Masala Dosa", 29000, "Dosa Batter"),
    ("Steamed Idli", 24000, "Idli Batter"),
    ("Courtyard Poha", 23000, "Flattened Rice"),
    ("Banyan Breakfast Thali", 49000, "Breakfast Potatoes"),
    ("Tomato Basil Soup", 28000, "Tomatoes"),
    ("Paneer Tikka", 47000, "Paneer"),
    ("Lemon Rice", 33000, "Lemon Rice Grain"),
    ("Dal Tadka", 38000, "Yellow Lentils"),
    ("Garden Salad", 34000, "Salad Greens"),
    ("Roasted Vegetable Toast", 36000, "Bell Peppers"),
    ("Coconut Rice Pudding", 27000, "Coconut Milk"),
    ("Chocolate Pot", 31000, "Dark Chocolate"),
    ("Ginger Cooler", 18000, "Ginger"),
)
EXTRA_STOCK = ("Bath Soap", "Guest Slippers", "Linen Bags", "Room Tissue", "Laundry Detergent", "Bottled Water")
STOCK_NAMES = tuple(ingredient for _, _, ingredient in MENU) + EXTRA_STOCK
RECIPE_AMOUNT = Decimal("0.250")


@dataclass(frozen=True)
class Booking:
    number: str
    arrival: date
    departure: date
    status: str


def build_schedule(as_of: date, occupied: list[tuple[str, date, date]] | None = None) -> list[Booking]:
    randomizer = random.Random(RANDOM_SEED)
    busy = {number: [] for number in ROOM_NUMBERS}
    for number, first, last in occupied or []:
        if number in busy:
            busy[number].append((first, last))
    schedule: list[Booking] = []
    for status, count in BOOKINGS.items():
        if status == "checked_out":
            intervals = [(day, day + nights) for day in range(-90, -1) for nights in range(1, 5) if day + nights < 0]
        elif status == "checked_in":
            intervals = [(day, departure) for day in range(-3, 0) for departure in range(1, 5)]
        else:
            intervals = [(day, day + nights) for day in range(0, 30) for nights in range(1, 5) if day + nights <= 30]
        candidates = [
            (number, as_of + timedelta(days=start), as_of + timedelta(days=end))
            for number in ROOM_NUMBERS
            if number != "203" or status == "checked_out"
            for start, end in intervals
        ]
        randomizer.shuffle(candidates)
        created = 0
        for number, arrival, departure in candidates:
            if any(arrival < last and first < departure for first, last in busy[number]):
                continue
            schedule.append(Booking(number, arrival, departure, status))
            busy[number].append((arrival, departure))
            created += 1
            if created == count:
                break
        if created != count:
            raise ValueError(f"Could only place {created} of {count} {status} fixtures around existing reservations")
    return schedule


def fixture_rows(hotel_id, as_of, schedule, rooms, menu, assignees, owner_id):
    """Build insert batches in foreign-key dependency order.

    Historical snapshots model closed demo transactions without dispatching live events.
    """
    batches = {
        model: [] for model in (
            Guest, Reservation, Stay, Order, OrderItem, ServiceRequest, StaffTask,
            Invoice, InvoiceLine, Payment, Feedback, Notification,
        )
    }
    randomizer = random.Random(RANDOM_SEED)
    prefix = f"BANYANP-{as_of:%Y%m%d}"

    def add(model, **fields):
        row_id = uuid.uuid5(hotel_id, f"{prefix}:{model.__tablename__}:{len(batches[model])}")
        batches[model].append({"id": row_id, "hotel_id": hotel_id, **fields})
        return row_id

    anchor = datetime.combine(as_of, time.min, DEMO_TIMEZONE)
    guests = [
        add(Guest, name=f"{first} {last} (Demo)", email=f"guest-{index + 1:03}@stayos.example")
        for index, (first, last) in enumerate((first, last) for first in FIRST_NAMES for last in LAST_NAMES)
    ]
    for i, booking in enumerate(schedule):
        room_id, capacity, rate = rooms[booking.number]
        checkin = datetime.combine(booking.arrival, time(14), DEMO_TIMEZONE)
        checkout = datetime.combine(booking.departure, time(11), DEMO_TIMEZONE)
        historical = booking.status == "checked_out"
        booked_at = min(checkin - timedelta(days=randomizer.randint(1, 12)), anchor - timedelta(hours=1))
        reservation = add(
            Reservation, guest_id=guests[i % GUEST_COUNT], room_id=room_id, arrival_date=booking.arrival,
            departure_date=booking.departure, guests_count=randomizer.randint(1, capacity),
            status=booking.status, nightly_rate_snapshot=rate, booking_reference=f"{prefix}-{i + 1:03}",
            created_at=booked_at, updated_at=checkout if historical else checkin if booking.status == "checked_in" else booked_at,
        )
        if booking.status == "confirmed":
            continue

        stay = add(Stay, reservation_id=reservation, room_id=room_id, checked_in_at=checkin,
                   checked_out_at=checkout if historical else None, created_at=checkin,
                   updated_at=checkout if historical else checkin)
        order_costs = []
        order_count = (2 if i < 16 else 1) if historical else 1
        for j in range(order_count):
            menu_id, price = randomizer.choice(menu)
            quantity = randomizer.randint(1, 3)
            created = checkin + timedelta(hours=j + 2) if historical else anchor - timedelta(minutes=120 - j)
            status = ("cancelled" if i % 13 == 0 else "delivered") if historical else (
                "placed", "placed", "accepted", "preparing", "ready", "delivered"
            )[i - BOOKINGS["checked_out"]]
            total = quantity * price
            order = add(Order, stay_id=stay, status=status, total_paise=total, created_at=created,
                        updated_at=created + timedelta(minutes=25 if historical else 5))
            add(OrderItem, order_id=order, menu_item_id=menu_id, quantity=quantity, unit_price_snapshot=price,
                created_at=created, updated_at=created)
            if status == "delivered":
                order_costs.append((order, total))

        room_total = rate * (booking.departure - booking.arrival).days
        subtotal = room_total + sum(amount for _, amount in order_costs)
        settled_at = checkout - timedelta(minutes=10)
        invoice = add(Invoice, stay_id=stay, total_paise=subtotal, status="paid" if historical else "draft",
                      finalized_at=settled_at if historical else None, created_at=checkin,
                      updated_at=settled_at if historical else anchor)
        lines = [("room_night", reservation, "Room nights", room_total), *(
            ("order", order, "In-room dining", amount) for order, amount in order_costs
        )]
        for source_type, source_id, description, amount in lines:
            line_at = settled_at if historical else anchor
            add(InvoiceLine, invoice_id=invoice, source_type=source_type, source_id=source_id,
                description=description, amount_paise=amount, created_at=line_at, updated_at=line_at)
        if historical:
            add(Payment, invoice_id=invoice, provider="manual_demo", provider_reference=f"{prefix}-{i + 1:03}",
                amount_paise=subtotal, currency="INR", status="captured", created_at=settled_at, updated_at=settled_at)
            if i < 40:
                rating = randomizer.choices((2, 3, 4, 5), weights=(1, 2, 8, 19))[0]
                notes = {2: "The room needed a follow-up on arrival.", 3: "A comfortable room. Service was slower in the evening.",
                         4: "Quiet courtyard and a smooth arrival.", 5: "Warm welcome and prompt in-room service."}
                add(Feedback, stay_id=stay, rating=rating, comment=notes[rating],
                    created_at=checkout + timedelta(hours=2), updated_at=checkout + timedelta(hours=2))

        tasks = []
        if historical and i < 29:
            tasks.append((CATEGORIES[i % 3], "completed"))
        if historical and i < 9:
            tasks.append((CATEGORIES[3 + i % 3], "completed"))
        if not historical:
            slot = i - BOOKINGS["checked_out"]
            tasks.append((CATEGORIES[slot % 3], ("pending", "assigned", "in_progress", "completed")[slot % 4]))
            tasks.append((CATEGORIES[3 + slot % 3], ("pending", "in_progress", "assigned")[slot % 3]))
        for (category, title), status in tasks:
            department = CATEGORY_TO_DEPARTMENT[category]
            priority = "high" if department == "maintenance" else "normal"
            overdue = not historical and status != "completed" and i % 2 == 0
            request_at = checkin + timedelta(hours=1) if historical else anchor - timedelta(minutes=120 if overdue else 10)
            due = request_at + timedelta(minutes=PRIORITY_SLA_MINUTES[priority])
            accepted = request_at + timedelta(minutes=5 + i % 12) if status in ("in_progress", "completed") else None
            completed = accepted + timedelta(minutes=15 + i % 8) if status == "completed" else None
            updated = completed or accepted or request_at
            request = add(ServiceRequest, stay_id=stay, category=category, description=title,
                          priority=priority, status="open" if status == "pending" else status,
                          due_at=due, created_at=request_at, updated_at=updated)
            add(StaffTask, request_id=request, room_id=room_id, department=department, title=title,
                status=status, due_at=due, accepted_at=accepted, completed_at=completed,
                assigned_membership_id=None if status == "pending" else assignees[department],
                escalated_at=anchor if overdue else None, created_at=request_at, updated_at=anchor if overdue else updated)

    for i in range(30):
        booking = schedule[BOOKINGS["checked_out"] + BOOKINGS["checked_in"] + i]
        created = anchor - timedelta(hours=2 + i * 3)
        add(Notification, channel="in_app", recipient_ref=str(owner_id), template="demo_arrival",
            subject=f"Review upcoming arrival on {booking.arrival:%d %b}", body=f"Room {booking.number} has a confirmed demo reservation.",
            status="sent", sent_at=created, dedupe_key=f"{prefix}:arrival:{i}", created_at=created, updated_at=created)
    return batches


def dry_run(as_of: date) -> dict:
    schedule = build_schedule(as_of)
    namespace = uuid.NAMESPACE_URL
    rooms = {number: (uuid.uuid5(namespace, number), 2, 350000) for number in ROOM_NUMBERS}
    menu = [(uuid.uuid5(namespace, name), price) for name, price, _ in MENU]
    batches = fixture_rows(namespace, as_of, schedule, rooms, menu, dict.fromkeys(("housekeeping", "maintenance"), namespace), namespace)
    return {
        "as_of": as_of.isoformat(),
        "random_seed": RANDOM_SEED,
        "rooms": len(ROOM_NUMBERS),
        "categories": 3,
        "menu_items": len(MENU),
        "inventory_items": len(STOCK_NAMES),
        "knowledge_documents": 8,
        "rows": {model.__tablename__: len(rows) for model, rows in batches.items()},
        "reservations_by_status": dict(Counter(item.status for item in schedule)),
        "requests_by_department": dict(Counter(CATEGORY_TO_DEPARTMENT[row["category"]] for row in batches[ServiceRequest])),
    }
