const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });

// Prices arrive as text and are formatted as text, so no float is involved.
export const money = (text) => rupees.format(text);
export const number = (value) => new Intl.NumberFormat("en-IN").format(value);
export const day = (text) =>
  new Date(`${text}T00:00:00`).toLocaleDateString("en-IN", {
    day: "numeric", month: "short", year: "numeric",
  });
export const time = (text) =>
  new Date(text).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });

export const OUTCOMES = {
  auto_accept: { label: "Accepted", icon: "✓" },
  reject: { label: "Rejected", icon: "✕" },
  human_approval: { label: "Needs a human", icon: "!" },
};

export const REASONS = {
  rule_matched: "A rule asked for this",
  no_matching_rule: "No rule matches",
  rules_disagree: "Matching rules disagree",
  fields_not_covered: "The rule does not cover every difference",
  unknown_order: "Unknown order",
  item_mismatch: "Different item",
  supplier_rejected: "Rejected by the supplier",
  backorder: "Backorder",
  partial_backorder: "Partial backorder",
  item_hold: "Item on hold",
  item_substitution: "Item substitution",
  uom_change: "Unit of measure change",
  part_number_correction: "Part number correction",
  unknown_code: "Unknown acknowledgment code",
  conflicting_message: "The message contradicts itself",
  unreadable_line: "The line cannot be read safely",
  po_mismatch: "Does not repeat our PO correctly",
  unsupported_date: "Not a delivery date",
  no_lines: "No lines in the message",
};

/** Cut long decimals for display, and say so, so 5.00002 never looks like 5. */
function percent(text) {
  const [whole, decimals = ""] = text.replace("-", "").split(".");
  const short = decimals.slice(0, 6).replace(/0+$/, "");
  const cut = /[1-9]/.test(decimals.slice(6)) ? "about " : "";
  return `${cut}${whole}${short && `.${short}`}%`;
}

/** Each difference in words, keyed by field. Fields that match are left out. */
export function describe(differences) {
  const words = {};
  if (!differences || differences.order_found === false || differences.compared === false) return words;
  const { item_matches, quantity_change, unit_price_change, price_change_percent,
    delay_days } = differences;
  if (!item_matches) words.item = "different item";
  if (quantity_change) {
    words.quantity = `${number(Math.abs(quantity_change))} ${quantity_change < 0 ? "short" : "extra"}`;
  }
  if (/[1-9]/.test(unit_price_change)) {
    const down = unit_price_change.startsWith("-");
    words.unit_price = `${money(unit_price_change.replace("-", ""))} ${down ? "lower" : "higher"} (${percent(price_change_percent)})`;
  }
  if (delay_days) {
    const days = Math.abs(delay_days);
    words.delivery_date = `${days} ${days === 1 ? "day" : "days"} ${delay_days < 0 ? "early" : "late"}`;
  }
  return words;
}
