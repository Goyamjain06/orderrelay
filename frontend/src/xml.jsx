import { useState } from "react";
import { describe } from "./format.js";

/** Long text wraps, and a button says how much more there is below. */
export function Code({ text, children, below = "", startOpen = false }) {
  const [open, setOpen] = useState(startOpen);
  const lines = text.trimEnd().split("\n").length;
  const long = lines > 20;
  return (
    <div className={`code ${long && !open ? "short" : ""}`}>
      <pre>{children ?? text}</pre>
      {long && (
        <button aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Show less" : `Show all ${lines} lines${below}`}
        </button>
      )}
    </div>
  );
}

const FIELDS = {
  OrderQuantity: "quantity", UnitPriceAmount: "unit_price",
  PromisedDeliveryDate: "delivery_date", CustomerItemNumber: "item",
};
const PARTS = /<(?:[\w.-]+:)?Lines[\s>]|<((?:[\w.-]+:)?([\w.-]+))>([^<]*)<\/\1>/g;
const plain = (text) => (/^\d+\.\d*$/.test(text) ? text.replace(/\.?0+$/, "") : text);

/** The supplier's XML with every changed value marked. A value is marked only
    if it equals what the server read for that line. */
export function Xml({ text, lines }) {
  const parts = [];
  let line = -1;
  let end = 0;
  for (const found of text.matchAll(PARTS)) {
    const [whole, , tag, value] = found;
    if (tag === undefined) {
      line += 1;
      continue;
    }
    const field = FIELDS[tag];
    const read = lines[line];
    if (!field || !read || !describe(read.differences)[field]) continue;
    const given = field === "delivery_date" ? value.trim().slice(0, 10) : value.trim();
    if (plain(given) !== plain(String(read[field]))) continue;
    const start = found.index + whole.indexOf(">") + 1;
    parts.push(text.slice(end, start), <mark key={start}>{value}</mark>);
    end = start + value.length;
  }
  const marked = parts.length / 2;
  return (
    <Code text={text} startOpen={window.matchMedia("(min-width: 821px)").matches}
      below={marked > 0 ? ` with ${marked} changed ${marked === 1 ? "value" : "values"}` : ""}>
      {parts}{text.slice(end)}
    </Code>
  );
}
