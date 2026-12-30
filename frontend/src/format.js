const rupees = new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", trailingZeroDisplay: "stripIfInteger",
});

// Prices arrive as text and are formatted as text, so no float is involved.
export const money = (text) => rupees.format(text);
export const number = (value) => new Intl.NumberFormat("en-IN").format(value);
export const day = (text) =>
  new Date(`${text}T00:00:00`).toLocaleDateString("en-IN", {
    day: "numeric", month: "short", year: "numeric",
  });
/** In the visitor's own time zone, and it says which one. */
export const time = (text) =>
  new Date(text).toLocaleString("en-IN", {
    day: "numeric", month: "short", year: "numeric",
    hour: "numeric", minute: "2-digit", timeZoneName: "short",
  });

/** "PO-7001#2" is an ID. People read "PO-7001, line 2". */
export const orderName = (id) => id.replace(/#(\d+)$/, ", line $1").replace(/#\?$/, ", unknown line");
/** Lines of one XML message share its ID: "ACK-1#2" came in message ACK-1. */
export const messageName = ({ message_id: id, order_id: order }) =>
  (order.includes("#") ? id.replace(/#\d+$/, "") : id);

/** What an answer does to the line total. The server did the arithmetic. */
export function costWords(cost) {
  if (!cost) return null;
  if (cost.quantity_changed) {
    return `Line total ${money(cost.ordered_total)} → ${money(cost.new_total)}`;
  }
  if (!/[1-9]/.test(cost.change)) return "Same total cost";
  const less = cost.change.startsWith("-");
  const units = `${number(cost.quantity)} ${cost.quantity === 1 ? "unit" : "units"}`;
  return `${money(cost.change.replace("-", ""))} ${less ? "less" : "more"} for ${units}`;
}

export const OUTCOMES = {
  auto_accept: { label: "Accepted", icon: "✓" },
  reject: { label: "Rejected", icon: "✕" },
  human_approval: { label: "Needs a human", icon: "!" },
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

/** What the supplier changed, with old and new values, such as "50 → 30 units".
    With `earlier`, the same line in the answer before, also what they revised. */
export function changes(order, line, earlier) {
  const words = describe(line.differences);
  const list = [];
  if (!order) return Object.values(words);
  if (earlier) {
    const was = describe(earlier.differences).delivery_date ?? "on time";
    const now = words.delivery_date ?? "on time";
    if (was !== now) words.delivery_date = `${was} → ${now}`;
  }
  if (words.item) list.push(`${order.item} → ${line.item}`);
  if (words.quantity) list.push(`${number(order.quantity)} → ${number(line.quantity)} units`);
  if (words.unit_price) {
    const { price_change_percent: change } = line.differences;
    const sign = change.startsWith("-") ? "−" : "+";
    list.push(`${money(order.unit_price)} → ${money(line.unit_price)} (${sign}${percent(change)})`);
  }
  if (words.delivery_date) list.push(words.delivery_date);
  return list;
}

/** The same check as in the API, which has the last word. */
const plain = (name) => name.normalize("NFKC").trim().replace(/\s+/g, " ").toLowerCase();
export const sameName = (one, other) => plain(one) === plain(other);

/** "written by A, approved by B", as far as it is known. */
export const people = ({ written_by: author, approved_by: approver }) =>
  `written by ${author ?? "an unrecorded author"}${approver ? `, approved by ${approver}` : ""}`;
