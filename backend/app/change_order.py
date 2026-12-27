"""The change order an ERP would need for the accepted changes. Pure.

Only a preview: nothing is sent anywhere. Field names follow the documented
mapping from the acknowledgment to the changePurchaseOrder service.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from app.cost import cost_impact

LABEL = "Preview, not connected to an ERP"


def preview(po_number: str, messages: Sequence[Mapping[str, Any]],
            lines: Sequence[Mapping[str, Any]]) -> dict | None:
    """`lines` holds only the current answer for each line of the PO.

    None when no accepted line changes the purchase order.
    """
    changed = [(line, entry) for line in lines if (entry := _entry(line))]
    if not changed:
        return None
    entries = sorted((entry for _, entry in changed), key=lambda e: int(e["LineNumber"]))
    # The header of the newest message that changes something here.
    used = {line["ack_message_id"] for line, _ in changed}
    message = max((m for m in messages if m["id"] in used), key=lambda m: m["id"])
    order = {"OrderNumber": po_number}
    if message["supplier_order_number"]:
        order["SupplierOrderNumber"] = message["supplier_order_number"]
    order["ChangeOrderDescription"] = message["header_reason"] or "Change to the Order"
    order["ChangeOrderInitiatingParty"] = "SUPPLIER"
    order["PurchaseOrderEntryLine"] = entries
    return {
        "label": LABEL,
        "filled_in_by_erp": ["SoldToLegalEntityId", "ScheduleNumber"],
        # Beside the change order, not in it: the mapping has no field for this.
        "cost_impact": sorted(
            ({"line_number": line["line_number"], **cost_impact(line)} for line, _ in changed),
            key=lambda c: int(c["line_number"])),
        "changePurchaseOrder": order,
    }


def _entry(line: Mapping[str, Any]) -> dict[str, Any] | None:
    accepted = line["outcome"] == "auto_accept" or line["action"] == "approve"
    differences = line["differences"] or {}
    # Lines the engine never compared (a backorder, say) have no simple change,
    # and the mapping has no field for a different item.
    if not accepted or not differences.get("item_matches"):
        return None

    changes, schedule = {}, {}
    if line["unit_price"] != line["o_unit_price"]:
        changes["Price"] = str(line["unit_price"])
    if line["quantity"] != line["o_quantity"]:
        changes["Quantity"] = schedule["Quantity"] = line["quantity"]
    if line["delivery_date"] != line["o_delivery_date"]:
        schedule["PromisedDeliveryDate"] = line["delivery_date"].isoformat()
    if not changes and not schedule:
        return None

    reasons = [ack["AcknowledgmentReason"] for ack in line["acknowledgments"]
               if "AcknowledgmentReason" in ack]
    common = {"ChangeReason": "; ".join(reasons) or "Not Provided", "Action": "CHANGE"}
    entry = {"LineNumber": line["line_number"], **changes, **common}
    if schedule:
        entry["PurchaseOrderEntrySchedule"] = {**schedule, **common}
    return entry
