"""The sample purchase order, the supplier's answer and the rule for the demo.

    python -m app.sample order    the purchase order as JSON
    python -m app.sample xml      the supplier's first answer
    python -m app.sample revised  the supplier's revised answer

Every date is relative to `today`, so the sample never looks out of date and
the supplier's order date is never in the future.
"""

import json
import sys
from datetime import date, timedelta

PO_NUMBER = "PO-7001"
RULE = {
    "name": "Delivery and price",
    "text": "Accept delays up to 3 days if the price is the same. "
            "Send price increases above 5% for approval. "
            "Reject delays of more than 10 days.",
}
# Clickable in the hosted demo, with recorded model answers. The last one is
# vague on purpose: the model should ask, not guess.
EXAMPLES = (
    RULE["text"],
    "Accept deliveries up to 5 days late if the price and quantity are unchanged.",
    "Accept price increases up to 8%. Reject anything more than 10 days late.",
    "Send it to me if fewer than 90% of the units are available.",
    "Accept small delays.",
)
DUE_IN_DAYS = 30


def purchase_order(today: date) -> dict:
    due = (today + timedelta(days=DUE_IN_DAYS)).isoformat()
    lines = (
        ("LAPTOP-14", "NW-LT14", 100, "50000.00"),
        ("DOCK-USBC", "NW-DK02", 100, "8000.00"),
        ("MONITOR-27", "NW-MN27", 50, "18000.00"),
    )
    return {"po_number": PO_NUMBER, "lines": [
        {"line_number": number, "item": item, "supplier_item": supplier_item, "uom": "EA",
         "quantity": quantity, "unit_price": price, "delivery_date": due}
        for number, (item, supplier_item, quantity, price) in enumerate(lines, start=1)
    ]}


def acknowledgment(today: date, revised: bool = False) -> str:
    """Line 1 is 5 days late, line 2 costs 7% more, line 3 is short and late.

    In the revised answer line 1 is only 2 days late. The rest stays the same.
    """
    due = today + timedelta(days=DUE_IN_DAYS)
    delay, reason = (2, "Faster carrier found") if revised else (5, "Carrier delay")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<n1:B2BPurchaseOrderAcknowledgment xmlns:n1="urn:orderrelay:sample">
  <n1:OrderNumber>{PO_NUMBER}</n1:OrderNumber>
  <n1:SupplierOrderNumber>SO-88120</n1:SupplierOrderNumber>
  <n1:OrderDate>{today - timedelta(days=2)}T09:30:00Z</n1:OrderDate>
  <n1:AcknowledgmentCode>CHANGE</n1:AcknowledgmentCode>
  <n1:AcknowledgmentReason>Supplier changes</n1:AcknowledgmentReason>
  <n1:Lines>
    <n1:LineNumber>1</n1:LineNumber>
    <n1:SupplierItemNumber>NW-LT14</n1:SupplierItemNumber>
    <n1:CustomerItemNumber>LAPTOP-14</n1:CustomerItemNumber>
    <n1:OrderQuantity>100</n1:OrderQuantity>
    <n1:UnitOfMeasureCode>EA</n1:UnitOfMeasureCode>
    <n1:UnitPriceAmount>50000.00</n1:UnitPriceAmount>
    <n1:Acknowledgments>
      <n1:AcknowledgmentCode>LINECHANGE</n1:AcknowledgmentCode>
      <n1:AcknowledgmentReason>{reason}</n1:AcknowledgmentReason>
      <n1:PromisedDeliveryDate>{due + timedelta(days=delay)}T00:00:00Z</n1:PromisedDeliveryDate>
    </n1:Acknowledgments>
  </n1:Lines>
  <n1:Lines>
    <n1:LineNumber>2</n1:LineNumber>
    <n1:SupplierItemNumber>NW-DK02</n1:SupplierItemNumber>
    <n1:CustomerItemNumber>DOCK-USBC</n1:CustomerItemNumber>
    <n1:OrderQuantity>100</n1:OrderQuantity>
    <n1:UnitOfMeasureCode>EA</n1:UnitOfMeasureCode>
    <n1:UnitPriceAmount>8000.00</n1:UnitPriceAmount>
    <n1:Acknowledgments>
      <n1:AcknowledgmentCode>PRICECHANGE</n1:AcknowledgmentCode>
      <n1:AcknowledgmentReason>Component cost increase</n1:AcknowledgmentReason>
      <n1:UnitPriceAmount>8560.00</n1:UnitPriceAmount>
    </n1:Acknowledgments>
  </n1:Lines>
  <n1:Lines>
    <n1:LineNumber>3</n1:LineNumber>
    <n1:SupplierItemNumber>NW-MN27</n1:SupplierItemNumber>
    <n1:CustomerItemNumber>MONITOR-27</n1:CustomerItemNumber>
    <n1:OrderQuantity>50</n1:OrderQuantity>
    <n1:UnitOfMeasureCode>EA</n1:UnitOfMeasureCode>
    <n1:UnitPriceAmount>18000.00</n1:UnitPriceAmount>
    <n1:Acknowledgments>
      <n1:AcknowledgmentCode>QUANTITYCHANGE</n1:AcknowledgmentCode>
      <n1:AcknowledgmentReason>Limited stock</n1:AcknowledgmentReason>
      <n1:OrderQuantity>30</n1:OrderQuantity>
    </n1:Acknowledgments>
    <n1:Acknowledgments>
      <n1:AcknowledgmentCode>RESCHEDULE</n1:AcknowledgmentCode>
      <n1:AcknowledgmentReason>Next production run</n1:AcknowledgmentReason>
      <n1:PromisedDeliveryDate>{due + timedelta(days=14)}T00:00:00Z</n1:PromisedDeliveryDate>
    </n1:Acknowledgments>
  </n1:Lines>
</n1:B2BPurchaseOrderAcknowledgment>
"""


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) == 2 else ""
    if what == "order":
        print(json.dumps(purchase_order(date.today()), indent=2))
    elif what in ("xml", "revised"):
        print(acknowledgment(date.today(), revised=what == "revised"), end="")
    else:
        sys.exit(__doc__)
