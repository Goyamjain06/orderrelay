import { useEffect, useState } from "react";
import { useLoad } from "./api.js";
import { number } from "./format.js";
import Audit from "./pages/Audit.jsx";
import Failed from "./pages/Failed.jsx";
import Home from "./pages/Home.jsx";
import Operations from "./pages/Operations.jsx";
import PurchaseOrders from "./pages/PurchaseOrders.jsx";
import Queue from "./pages/Queue.jsx";
import Rules from "./pages/Rules.jsx";

const PAGES = {
  home: ["Demo", Home],
  orders: ["Purchase orders", PurchaseOrders],
  rules: ["Rules", Rules],
  queue: ["Approval queue", Queue],
  audit: ["Audit log", Audit],
  failed: ["Failed", Failed],
  operations: ["Operations", Operations],
};
const currentPage = () => {
  const name = window.location.hash.slice(1);
  return name in PAGES ? name : "home";
};

export default function App() {
  const [page, setPage] = useState(currentPage);
  const overview = useLoad("/overview", 3);

  useEffect(() => {
    const change = () => {
      setPage(currentPage());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);

  // On a phone the menu scrolls sideways: keep the current page in view.
  useEffect(() => {
    document.querySelector("nav a[aria-current]").scrollIntoView({ block: "nearest", inline: "center" });
  }, [page]);

  const [title, Page] = PAGES[page];
  const badges = {
    queue: overview.data?.waiting_for_review,
    failed: overview.data?.failed,
  };
  return (
    <>
      <header>
        <a className="brand" href="#home">OrderRelay</a>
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
        {page !== "home" && <h1>{title}</h1>}
        <Page overview={overview} />
      </main>
    </>
  );
}
