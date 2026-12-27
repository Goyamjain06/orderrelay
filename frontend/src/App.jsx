import { useEffect, useState } from "react";
import { useLoad } from "./api.js";
import { number } from "./format.js";
import Audit from "./pages/Audit.jsx";
import Failed from "./pages/Failed.jsx";
import Overview from "./pages/Overview.jsx";
import PurchaseOrders from "./pages/PurchaseOrders.jsx";
import Queue from "./pages/Queue.jsx";
import Rules from "./pages/Rules.jsx";

const PAGES = {
  overview: ["Overview", Overview],
  orders: ["Purchase orders", PurchaseOrders],
  queue: ["Approval queue", Queue],
  rules: ["Rules", Rules],
  failed: ["Failed", Failed],
  audit: ["Audit log", Audit],
};
const currentPage = () => {
  const name = window.location.hash.slice(1);
  return name in PAGES ? name : "overview";
};

export default function App() {
  const [page, setPage] = useState(currentPage);
  const overview = useLoad("/overview", 3);

  useEffect(() => {
    const change = () => setPage(currentPage());
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);

  const [title, Page] = PAGES[page];
  const badges = {
    queue: overview.data?.waiting_for_review,
    failed: overview.data?.failed,
  };
  return (
    <>
      <header>
        <strong>OrderRelay</strong>
        <nav>
          {Object.entries(PAGES).map(([name, [label]]) => (
            <a key={name} href={`#${name}`} aria-current={name === page ? "page" : undefined}>
              {label}
              {badges[name] > 0 && <span className="badge">{number(badges[name])}</span>}
            </a>
          ))}
        </nav>
      </header>
      <main>
        <h1>{title}</h1>
        <Page overview={overview} />
      </main>
    </>
  );
}
