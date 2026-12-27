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
export const time = (text) =>
  new Date(text).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });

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

/** What the supplier changed, with old and new values, such as "50 → 30 units". */
export function changes(order, line) {
  const words = describe(line.differences);
  const list = [];
  if (!order) return Object.values(words);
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
