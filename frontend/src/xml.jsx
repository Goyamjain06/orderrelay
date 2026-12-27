import { useEffect, useRef } from "react";
import { describe } from "./format.js";

/** Long text with whole lines, in a box of fixed height that scrolls by itself.
    The first marked part is brought into view, without moving the page. */
export function Code({ text, children, label, note }) {
  const box = useRef(null);
  useEffect(() => {
    const mark = box.current.querySelector("mark");
    if (!mark) return;
    const { clientHeight, clientWidth } = box.current;
    box.current.scrollTop = mark.offsetTop - clientHeight / 2;
    // A mark over several lines starts at the left, so stay there.
    const oneLine = !mark.textContent.includes("\n");
    box.current.scrollLeft = oneLine ? mark.offsetLeft + mark.offsetWidth + 16 - clientWidth : 0;
  }, [text, note]);
  const lines = text.trimEnd().split("\n").length;
  return (
    <div className="code">
      <pre ref={box} tabIndex={0} role="region" aria-label={label}>{children ?? text}</pre>
      <small>{lines} lines{note && `, ${note}`}. Scroll to see all.</small>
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
    <Code text={text} label="Raw XML" note={marked > 0 && `${marked} changed ${marked === 1 ? "value" : "values"}`}>
      {parts}{text.slice(end)}
    </Code>
  );
}

/** JSON with some of its objects marked. `depth` is how far they are nested. */
export function Json({ value, marked, depth, label, note }) {
  const text = JSON.stringify(value, null, 2);
  const parts = [];
  let end = 0;
  for (const item of marked) {
    const part = JSON.stringify(item, null, 2).replaceAll("\n", `\n${"  ".repeat(depth)}`);
    const start = text.indexOf(part, end);
    if (start < 0) continue;
    parts.push(text.slice(end, start), <mark key={start}>{part}</mark>);
    end = start + part.length;
  }
  return <Code text={text} label={label} note={parts.length > 0 && note}>{parts}{text.slice(end)}</Code>;
}
