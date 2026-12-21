import { useState } from "react";
import { Link } from "react-router-dom";
import type { Tools } from "./Studio";
import { useWorkspace } from "./workspace";
import { objects, text } from "./types";

export function Lab({ tools }: { tools: Tools }) {
  const { snapshot } = useWorkspace();
  const [passport, setPassport] = useState(snapshot.experiments[0]?.id || "");
  const [data, setData] = useState("");
  const [windows, setWindows] = useState("2, 3, 5");
  const [rate, setRate] = useState(0);
  const [approved, setApproved] = useState("");
  const parse = (s: string) =>
    s
      .trim()
      .split(/[,\s]+/)
      .filter(Boolean)
      .map(Number);
  const results = tools.all("result");
  const trials = tools
    .all("trial")
    .filter((t) => !results.some((r) => r.body.trial === t.id));
  return (
    <div className="studio-grid">
      <section className="sheet">
        <h2>Rolling forecast comparison</h2>
        <p>
          Compare moving averages with the last observation on the same
          chronological test window. CPU only · 3 CPU seconds · 10,000
          observations maximum.
        </p>
        {!snapshot.experiments.length && (
          <Link className="text-link" to="/gaps">
            Approve a research direction to create a passport ↗
          </Link>
        )}
        <label>
          Experiment passport
          <select
            value={passport}
            onChange={(e) => setPassport(e.target.value)}
          >
            <option value="">Select a passport</option>
            {snapshot.experiments.map((r) => (
              <option key={r.id} value={r.id}>
                {text(r.body.title)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Numeric observations in time order
          <textarea
            rows={6}
            value={data}
            onChange={(e) => setData(e.target.value)}
            placeholder="Paste at least 12 values separated by spaces or commas"
          />
        </label>
        <label>
          Window sizes
          <input value={windows} onChange={(e) => setWindows(e.target.value)} />
        </label>
        <label>
          CPU cost per hour (USD)
          <input
            type="number"
            min="0"
            value={rate}
            onChange={(e) => setRate(+e.target.value)}
          />
        </label>
        <button
          className="button primary"
          disabled={!passport || tools.busy || !data.trim()}
          onClick={() =>
            tools.save(
              "prepare",
              {
                passport,
                values: parse(data),
                windows: parse(windows),
                hourly_rate: rate,
              },
              "Configuration ready for approval",
            )
          }
        >
          Validate configuration
        </button>
      </section>
      <section className="sheet">
        <h2>Execution approval</h2>
        {!trials.length && (
          <p>
            No pending configurations. Validation saves the exact inputs for
            your review.
          </p>
        )}
        {trials.map((t) => (
          <div className="entry" key={t.id}>
            <strong>
              {text(
                snapshot.experiments.find((p) => p.id === t.body.passport)?.body
                  .title,
              )}
            </strong>
            <p>
              Windows {String(t.body.windows)} · CPU rate{" "}
              {Number(t.body.hourly_rate)} USD/hour
            </p>
            <details>
              <summary>Review data and digest</summary>
              <p>{String(t.body.values)}</p>
              <code>{text(t.body.sha256)}</code>
            </details>
            <label className="check">
              <input
                type="checkbox"
                checked={approved === t.id}
                onChange={(e) => setApproved(e.target.checked ? t.id : "")}
              />
              I approve this saved configuration for execution.
            </label>
            <button
              className="button primary"
              disabled={approved !== t.id || tools.busy}
              onClick={() =>
                tools.save(
                  "execute",
                  { trial: t.id, approval: t.body.sha256, confirm: true },
                  "Experiment completed",
                )
              }
            >
              Run approved experiment
            </button>
          </div>
        ))}
      </section>
      {results.map((r) => {
        const rows = objects(r.body.comparisons);
        const max = Math.max(
          Number(r.body.baseline_mae),
          ...rows.map((x) => Number(x.mae)),
          0.001,
        );
        return (
          <article className="sheet wide" key={r.id}>
            <h2>Mean absolute error</h2>
            <p>
              {Number(r.body.test_count)} test observations ·{" "}
              {Number(r.body.seconds).toFixed(3)} seconds ·{" "}
              {Number(r.body.estimated_cost).toFixed(6)} USD
            </p>
            <p>Baseline · {Number(r.body.baseline_mae).toFixed(4)}</p>
            <progress value={Number(r.body.baseline_mae)} max={max} />
            {rows.map((row) => (
              <div key={Number(row.window)}>
                <p>
                  Window {Number(row.window)} · {Number(row.mae).toFixed(4)} ·
                  approximate difference interval{" "}
                  {String(row.approximate_interval)}
                </p>
                <progress value={Math.max(0, Number(row.mae))} max={max} />
              </div>
            ))}
            <p>{text(r.body.interpretation)}</p>
            <a
              className="button"
              href={"/api/v1" + tools.root + "/studio/package/" + r.id}
            >
              Download reproducibility package
            </a>
          </article>
        );
      })}
    </div>
  );
}
export function Simulation({ tools }: { tools: Tools }) {
  const [config, setConfig] = useState({
    agents: 12,
    rounds: 10,
    accuracy: 0.7,
    influence: 0.3,
    seed: 42,
  });
  const [observations, setObservations] = useState("");
  const result = tools.all("simulation")[0]?.body;
  const validation = result?.calibration as {
    size: number;
    observed: number;
    gap: number;
    brier: number;
  } | null;
  const history = (result?.history || []) as number[];
  return (
    <div className="studio-grid">
      <section className="sheet">
        <h2>Peer influence model</h2>
        <p>
          Each agent starts with a binary judgment. Every round it may adopt a
          randomly selected peer’s previous vote. The group stops at consensus
          or the round limit.
        </p>
        {Object.entries(config).map(([key, value]) => (
          <label key={key}>
            {key === "accuracy"
              ? "Initial probability of a correct vote"
              : key === "influence"
                ? "Probability of adopting a peer’s vote"
                : key}
            <input
              type="number"
              step={["accuracy", "influence"].includes(key) ? 0.05 : 1}
              value={value}
              onChange={(e) => setConfig({ ...config, [key]: +e.target.value })}
            />
          </label>
        ))}
        <label>
          Optional held-out initial votes (1 correct, 0 incorrect)
          <textarea
            rows={2}
            value={observations}
            onChange={(e) => setObservations(e.target.value)}
          />
        </label>
        <button
          className="button primary"
          disabled={tools.busy}
          onClick={() =>
            tools.save(
              "simulate",
              {
                ...config,
                observed: observations
                  .split(/[,\s]+/)
                  .filter(Boolean)
                  .map(Number),
              },
              "Simulation completed",
            )
          }
        >
          Run simulation
        </button>
      </section>
      <section className="sheet">
        <h2>Collective accuracy</h2>
        {result ? (
          <>
            <p>
              Stopped at {text(result.termination)} after {history.length - 1}{" "}
              rounds.
            </p>
            <svg
              role="img"
              aria-label="Correct votes by round"
              viewBox="-36 -3 440 184"
            >
              <g fontSize="12" fill="currentColor" textAnchor="end">
                {[0, 50, 100].map((n) => (
                  <g key={n}>
                    <text x="4" y={154 - n * 1.4}>
                      {n}%
                    </text>
                    <line
                      x1="10"
                      x2="390"
                      y1={150 - n * 1.4}
                      y2={150 - n * 1.4}
                      stroke="currentColor"
                      opacity=".18"
                    />
                  </g>
                ))}
                <text x="10" textAnchor="start" y="170">
                  Initial
                </text>
                <text x="390" y="170">
                  Round {history.length - 1}
                </text>
              </g>
              <path d="M10 10V150H390" stroke="currentColor" fill="none" />
              <polyline
                points={history
                  .map(
                    (v, i) =>
                      10 +
                      (i * 380) / Math.max(1, history.length - 1) +
                      "," +
                      (150 - 140 * v),
                  )
                  .join(" ")}
                fill="none"
                stroke="var(--accent)"
                strokeWidth="3"
              />
              {history.map((v, i) => (
                <circle
                  key={i}
                  cx={10 + (i * 380) / Math.max(1, history.length - 1)}
                  cy={150 - 140 * v}
                  r="3"
                  fill="currentColor"
                >
                  <title>
                    Round {i} · {Math.round(v * 100)}%
                  </title>
                </circle>
              ))}
            </svg>
            {validation && (
              <p>
                Calibration on {validation.size} votes · observed accuracy{" "}
                {validation.observed.toFixed(3)} · predicted minus observed{" "}
                {validation.gap.toFixed(3)} · Brier score{" "}
                {validation.brier.toFixed(3)}
              </p>
            )}
            <h3>Sensitivity across 50 seeds</h3>
            <table>
              <thead>
                <tr>
                  <th>Influence</th>
                  <th>Mean accuracy</th>
                  <th>False consensus</th>
                </tr>
              </thead>
              <tbody>
                {objects(result.sensitivity).map((x) => (
                  <tr key={Number(x.influence)}>
                    <td>{Number(x.influence)}</td>
                    <td>{Math.round(Number(x.mean_accuracy) * 100)}%</td>
                    <td>{Math.round(Number(x.false_consensus) * 100)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        ) : (
          <p>
            Run the model to compare agreement, accuracy and false consensus.
          </p>
        )}
      </section>
    </div>
  );
}
