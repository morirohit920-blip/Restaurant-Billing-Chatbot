# PythonCafe Billing System

A command-line restaurant billing tool in Python. It takes an order, applies a
discount, tax and tip, collects customer feedback and generates a PDF invoice.

## Features
- 15-item menu; repeated items are merged into one invoice line
- 5% discount on orders of Rs 500 or more, 10% tax applied after discount
- Tip as a flat amount or a percentage, validated before use
- Phone and email validation
- Unique invoice number; PDFs saved to `invoices/`
- Feedback logged to `customer_feedback.csv`
- Unit tests for all billing logic (`pytest`)

## Tech
Python 3.10+, `fpdf2`, `decimal` for exact money arithmetic, `dataclasses`, `pytest`.

## Run
```bash
pip install fpdf2 pytest
python billing.py
pytest
```

## Design notes
- Business logic (`calculate_bill`, `parse_tip`) is separate from I/O, so it is unit-testable.
- Uses `Decimal` instead of floats to avoid rounding errors on invoices.
