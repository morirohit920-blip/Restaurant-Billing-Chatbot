"""PythonCafe billing system.

A command-line restaurant billing tool that takes an order, applies a
discount, tax and tip, collects customer feedback and generates a PDF invoice.
"""

from __future__ import annotations

import csv
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
CAFE_NAME = "PythonCafe"
CURRENCY = "Rs"

MENU: dict[str, Decimal] = {
    name: Decimal(price)
    for name, price in {
        "burger": 120, "pizza": 250, "fries": 80, "cola": 40,
        "ice cream": 60, "sandwich": 110, "pasta": 220, "coffee": 90,
        "tea": 50, "soup": 150, "naan": 25, "paneer tikka": 280,
        "chicken curry": 320, "rice": 70, "momos": 130,
    }.items()
}

TAX_RATE = Decimal("0.10")             # 10% tax, applied after discount
DISCOUNT_THRESHOLD = Decimal("500")    # discount applies at or above this subtotal
DISCOUNT_RATE = Decimal("0.05")        # 5% discount

INVOICE_DIR = Path("invoices")
FEEDBACK_FILE = Path("customer_feedback.csv")

PHONE_RE = re.compile(r"^\+?\d{10,13}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Data models
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class OrderItem:
    name: str
    qty: int

    @property
    def unit_price(self) -> Decimal:
        return MENU[self.name]

    @property
    def line_total(self) -> Decimal:
        return self.unit_price * self.qty


@dataclass(frozen=True)
class Customer:
    name: str
    phone: str
    email: str


@dataclass(frozen=True)
class Bill:
    subtotal: Decimal
    discount: Decimal
    tax: Decimal
    tip: Decimal
    grand_total: Decimal


# --------------------------------------------------------------------------- #
# Pure business logic (no I/O, easy to unit-test)
# --------------------------------------------------------------------------- #
def money(value: Decimal) -> Decimal:
    """Round to 2 decimal places (half-up), the way invoices expect."""
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def parse_tip(raw: str, base: Decimal) -> Decimal:
    """Convert user input into a tip amount.

    Accepts "" (no tip), a flat amount ("50") or a percentage ("10%") of `base`.
    Raises ValueError on invalid input.
    """
    raw = raw.strip()
    if not raw:
        return Decimal("0.00")
    try:
        if raw.endswith("%"):
            pct = Decimal(raw[:-1])
            if not 0 <= pct <= 100:
                raise ValueError("Percentage must be between 0 and 100.")
            return money(base * pct / 100)
        amount = Decimal(raw)
    except InvalidOperation:
        raise ValueError("Use a number (50) or a percentage (10%).") from None
    if amount < 0:
        raise ValueError("Tip cannot be negative.")
    return money(amount)


def calculate_bill(order: list[OrderItem], tip_raw: str = "") -> Bill:
    """Compute every amount on the invoice from the order and tip input."""
    subtotal = sum((item.line_total for item in order), Decimal("0"))
    discount = money(subtotal * DISCOUNT_RATE) if subtotal >= DISCOUNT_THRESHOLD else Decimal("0.00")
    after_discount = subtotal - discount
    tax = money(after_discount * TAX_RATE)
    tip = parse_tip(tip_raw, after_discount)
    grand_total = money(after_discount + tax + tip)
    return Bill(money(subtotal), discount, tax, tip, grand_total)


def validate_phone(phone: str) -> bool:
    return bool(PHONE_RE.match(phone.replace(" ", "").replace("-", "")))


def validate_email(email: str) -> bool:
    return bool(EMAIL_RE.match(email))


# --------------------------------------------------------------------------- #
# Console input helpers
# --------------------------------------------------------------------------- #
def prompt_until_valid(prompt: str, validator, error: str) -> str:
    while True:
        value = input(prompt).strip()
        if validator(value):
            return value
        print(error)


def show_menu() -> None:
    print("\nMENU:")
    for item, price in MENU.items():
        print(f"  {item.title():<15} {CURRENCY} {price}")


def get_order() -> list[OrderItem]:
    quantities: dict[str, int] = {}  # merges repeated items into one line
    print("\nType an item name to order ('done' when finished):")
    while True:
        choice = input("Item name: ").strip().lower()
        if choice == "done":
            break
        if choice not in MENU:
            print(f"Sorry, '{choice}' is not on the menu.")
            continue
        qty = int(prompt_until_valid(
            f"Quantity for {choice.title()}: ",
            lambda v: v.isdigit() and int(v) > 0,
            "Enter a positive whole number.",
        ))
        quantities[choice] = quantities.get(choice, 0) + qty
        print(f"Added {qty} x {choice.title()}.")
    return [OrderItem(name, qty) for name, qty in quantities.items()]


def get_customer() -> Customer:
    print("\nCustomer details:")
    name = prompt_until_valid("Name: ", bool, "Name cannot be empty.")
    phone = prompt_until_valid("Phone: ", validate_phone, "Enter a valid phone number (10-13 digits).")
    email = prompt_until_valid("Email: ", validate_email, "Enter a valid email address.")
    return Customer(name, phone, email)


def get_tip(base: Decimal) -> str:
    while True:
        raw = input("Tip (flat like 50, or 10%; press Enter to skip): ")
        try:
            parse_tip(raw, base)
            return raw
        except ValueError as exc:
            print(f"Invalid tip: {exc}")


def get_feedback() -> tuple[str, int]:
    print("\nPlease give your feedback:")
    feedback = input("Feedback: ").strip()
    rating = int(prompt_until_valid(
        "Rating (1 to 5): ",
        lambda v: v.isdigit() and 1 <= int(v) <= 5,
        "Enter a rating between 1 and 5.",
    ))
    return feedback, rating


# --------------------------------------------------------------------------- #
# Persistence & PDF output
# --------------------------------------------------------------------------- #
def save_feedback(invoice_no: str, feedback: str, rating: int) -> None:
    new_file = not FEEDBACK_FILE.exists()
    with FEEDBACK_FILE.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(["timestamp", "invoice", "rating", "feedback"])
        writer.writerow([datetime.now().isoformat(timespec="seconds"), invoice_no, rating, feedback])


def _latin1(text: str) -> str:
    """The built-in PDF fonts only support Latin-1; replace anything else."""
    return text.encode("latin-1", "replace").decode("latin-1")


def generate_pdf(invoice_no: str, order: list[OrderItem], bill: Bill,
                 customer: Customer, feedback: str, rating: int) -> Path:
    INVOICE_DIR.mkdir(exist_ok=True)
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    def line(text: str, h: int = 7, align: str = "L") -> None:
        pdf.cell(0, h, _latin1(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align=align)

    # Header
    pdf.set_font("Helvetica", "B", 18)
    line(f"{CAFE_NAME} - Tax Invoice", h=10, align="C")
    pdf.set_font("Helvetica", size=11)
    line(f"Invoice No: {invoice_no}")
    line(f"Date: {datetime.now():%d-%m-%Y %H:%M:%S}")
    pdf.ln(4)

    # Customer
    pdf.set_font("Helvetica", "B", 12)
    line("Customer Details", h=8)
    pdf.set_font("Helvetica", size=11)
    line(f"Name: {customer.name}")
    line(f"Phone: {customer.phone}")
    line(f"Email: {customer.email}")
    pdf.ln(5)

    # Items table
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_fill_color(230, 230, 230)
    for width, label in ((70, "Item"), (25, "Qty"), (35, "Unit Price"), (40, f"Total ({CURRENCY})")):
        pdf.cell(width, 8, label, border=1, align="C", fill=True)
    pdf.ln()

    pdf.set_font("Helvetica", size=11)
    for item in order:
        pdf.cell(70, 8, item.name.title(), border=1)
        pdf.cell(25, 8, str(item.qty), border=1, align="C")
        pdf.cell(35, 8, f"{item.unit_price:.2f}", border=1, align="R")
        pdf.cell(40, 8, f"{item.line_total:.2f}", border=1, align="R")
        pdf.ln()

    # Totals
    pdf.ln(4)

    def total_row(label: str, amount: Decimal, bold: bool = False) -> None:
        pdf.set_font("Helvetica", "B" if bold else "", 12 if bold else 11)
        pdf.cell(130, 8, label, align="R")
        pdf.cell(40, 8, f"{CURRENCY} {amount:.2f}", border=1, align="R")
        pdf.ln()

    total_row("Subtotal", bill.subtotal)
    total_row("Discount (-)", bill.discount)
    total_row(f"Tax ({TAX_RATE * 100:.0f}%)", bill.tax)
    total_row("Tip", bill.tip)
    total_row("Grand Total", bill.grand_total, bold=True)

    # Feedback
    pdf.ln(6)
    pdf.set_font("Helvetica", "B", 12)
    line("Customer Feedback", h=8)
    pdf.set_font("Helvetica", size=11)
    pdf.multi_cell(0, 7, _latin1(f"Rating: {rating}/5\nFeedback: {feedback or '-'}"),
                   new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # Footer
    pdf.ln(5)
    pdf.set_font("Helvetica", "I", 10)
    line(f"Thank you for dining with {CAFE_NAME}!", h=8, align="C")

    path = INVOICE_DIR / f"{invoice_no}.pdf"
    pdf.output(str(path))
    return path


# --------------------------------------------------------------------------- #
# Main flow
# --------------------------------------------------------------------------- #
def place_order() -> None:
    show_menu()
    order = get_order()
    if not order:
        print("No items ordered.")
        return

    preview = calculate_bill(order)
    print(f"\nSubtotal: {CURRENCY} {preview.subtotal}")
    if preview.discount:
        print(f"Discount: -{CURRENCY} {preview.discount}")
    print(f"Tax ({TAX_RATE * 100:.0f}%): {CURRENCY} {preview.tax}")

    bill = calculate_bill(order, get_tip(preview.subtotal - preview.discount))
    print(f"Tip: {CURRENCY} {bill.tip}")
    print(f"Grand Total: {CURRENCY} {bill.grand_total}")

    customer = get_customer()
    feedback, rating = get_feedback()

    invoice_no = f"INV-{datetime.now():%Y%m%d-%H%M%S}"
    save_feedback(invoice_no, feedback, rating)
    try:
        path = generate_pdf(invoice_no, order, bill, customer, feedback, rating)
    except OSError as exc:
        logger.error("Could not write invoice: %s", exc)
        print("Sorry, the invoice could not be saved.")
        return
    print(f"\nInvoice saved to '{path}'")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    print(f"Welcome to {CAFE_NAME} Billing Bot!")
    actions = {"1": show_menu, "2": place_order}
    while True:
        print("\n1. Show Menu\n2. Place an Order\n3. Exit")
        choice = input("Enter option number: ").strip()
        if choice == "3":
            print("Goodbye!")
            break
        action = actions.get(choice)
        if action:
            action()
        else:
            print("Invalid input. Try again.")


if __name__ == "__main__":
    main()
