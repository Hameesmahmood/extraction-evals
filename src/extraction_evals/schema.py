"""The fields extracted from every invoice. The generator writes the true values in this shape, and the
models are asked for it (as a structured-output schema) from Wednesday."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

HEADER_FIELDS = (
    "invoice_number",
    "invoice_date",
    "due_date",
    "vendor_name",
    "customer_name",
    "currency",
    "subtotal",
    "tax",
    "total",
)


class LineItem(BaseModel):
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal


class Invoice(BaseModel):
    invoice_number: str = Field(description="The invoice's own number, not a purchase order or customer number.")
    invoice_date: date = Field(description="The date the invoice was issued.")
    due_date: date | None = Field(description="The payment due date, or null if the invoice gives none.")
    vendor_name: str = Field(description="The company that issued the invoice.")
    customer_name: str = Field(description="The company being billed.")
    currency: str = Field(description="ISO 4217 code, such as USD, GBP, EUR or CAD.")
    subtotal: Decimal = Field(description="The total before tax.")
    tax: Decimal | None = Field(description="The tax amount, or null if the invoice charges no tax.")
    total: Decimal = Field(description="The amount due for this invoice, including tax.")
    line_items: list[LineItem]


class Truth(BaseModel):
    """What the generator saves next to each PDF: the right answers, and what made the document hard."""

    document: str
    invoice: Invoice
    tags: dict[str, str | bool]


def _nullable(schema: dict) -> dict:
    return {"anyOf": [schema, {"type": "null"}]}


_MONEY = {"type": "number"}
_DATE = {"type": "string", "format": "date"}

# What the models are asked to return, as a JSON schema both providers accept for structured output.
# Types and formats only: what each field means is the prompt's job, so prompts can be compared.
EXTRACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "invoice_number": {"type": "string"},
        "invoice_date": _DATE,
        "due_date": _nullable(_DATE),
        "vendor_name": {"type": "string"},
        "customer_name": {"type": "string"},
        "currency": {"type": "string"},
        "subtotal": _MONEY,
        "tax": _nullable(_MONEY),
        "total": _MONEY,
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "quantity": _MONEY,
                    "unit_price": _MONEY,
                    "amount": _MONEY,
                },
                "required": ["description", "quantity", "unit_price", "amount"],
                "additionalProperties": False,
            },
        },
    },
    "required": [*HEADER_FIELDS, "line_items"],
    "additionalProperties": False,
}
