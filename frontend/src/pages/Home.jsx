import { useLoad } from "../api.js";
import { LineTable, Loaded } from "../ui.jsx";
import Demo from "./Demo.jsx";

export default function Home({ overview }) {
  const sample = useLoad("/sample");
  return (
    <Loaded state={sample}>
      {(data) => (
        <>
          <section className="hero">
            <div>
              <h1>Supplier changed your order. Accept, reject, or ask a human?</h1>
              <p>
                A manager writes a rule once in plain English, and OrderRelay checks every line of
                every supplier answer against it, sending anything unclear to a person.
              </p>
              <button className="main big" onClick={() =>
                document.getElementById("demo").scrollIntoView({ behavior: "smooth" })}>
                Run the demo
              </button>
            </div>
            <div className="panel">
              <h2>{data.po_number} <small>what the supplier changed</small></h2>
              <LineTable ordered={data.ordered} lines={data.lines} results={false} />
            </div>
          </section>
          <section id="demo">
            {data.demo_mode ? <Demo sample={data} overview={overview} onReset={sample.reload} /> : <SwitchedOff />}
          </section>
        </>
      )}
    </Loaded>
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
