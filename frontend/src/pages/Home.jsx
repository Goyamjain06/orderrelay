import { useState } from "react";
import { useLoad } from "../api.js";
import { RESULTS, RESULTS_LINK } from "../results.js";
import { LineTable, Loaded, StartDemo } from "../ui.jsx";
import Demo, { STEPS } from "./Demo.jsx";

/** The introduction, or the guided demo once it was started in this tab. */
export default function Home({ overview }) {
  const sample = useLoad("/sample");
  const [started, setStarted] = useState(() => sessionStorage.getItem("demo") === "started");
  const show = (demo) => {
    sessionStorage.setItem("demo", demo ? "started" : "");
    setStarted(demo);
    window.scrollTo(0, 0);
  };
  return (
    <Loaded state={sample}>
      {(data) => (data.demo_mode && started
        ? <Demo sample={data} overview={overview} onReset={sample.reload} onLeave={() => show(false)} />
        : <Introduction sample={data} onStart={async () => { await sample.reload(); show(true); }} />)}
    </Loaded>
  );
}

function Introduction({ sample, onStart }) {
  return (
    <>
      <section className="hero">
        <div>
          <h1>Supplier changed your order. Accept, reject, or ask a human?</h1>
          <p>
            A manager writes a rule once in plain English, and OrderRelay checks every line of
            every supplier answer against it, sending anything unclear to a person.
          </p>
          {sample.demo_mode ? <StartDemo className="main big" onReady={onStart}>Run the demo</StartDemo> : (
            <button className="main big" onClick={() =>
              document.getElementById("demo").scrollIntoView({ behavior: "smooth" })}>Run the demo</button>
          )}
          <p className="results">
            <a href={RESULTS_LINK}>Measured on a laptop</a>: {RESULTS.join(" · ")}
          </p>
        </div>
        <div className="panel">
          <h2>{sample.po_number} <small>what the supplier changed</small></h2>
          <LineTable ordered={sample.ordered} lines={sample.lines} results={false} />
        </div>
      </section>
      <section id="demo">
        {sample.demo_mode ? (
          <ol className="progress preview" aria-label="Steps of the demo">
            {STEPS.map((name, index) => <li key={name}><span>{index + 1}</span><em>{name}</em></li>)}
          </ol>
        ) : <SwitchedOff />}
      </section>
    </>
  );
}

function SwitchedOff() {
  return (
    <div className="panel">
      <h2>The demo runs in its own database</h2>
      <p>This is the real app, so sample data is kept out of it. Start the demo next to it, then open port 3001:</p>
      <pre>docker compose -f docker-compose.yml -f docker-compose.demo.yml up -d --build --wait db api worker web</pre>
      <a className="button" href="http://localhost:3001">Open localhost:3001</a>
    </div>
  );
}
