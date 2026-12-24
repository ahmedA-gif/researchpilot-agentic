import { useState } from "react";
import { ArrowRight, Play, Pause } from "lucide-react";
import { Horizon } from "./Horizon";

const steps = [
  [
    "Discover",
    "Start with a question.",
    "Find papers by topic or add your own PDFs to a private project.",
  ],
  [
    "Verify",
    "See the exact passage.",
    "Follow a citation to the highlighted words and check what the paper actually says.",
  ],
  [
    "Review",
    "Challenge a finding.",
    "Compare competing explanations and review objections before approving an experiment.",
  ],
];

export function Welcome({ create }: { create?: () => void }) {
  const [paused, pause] = useState(false);
  const [step, select] = useState(0);
  return (
    <section className="welcome" data-scene={step} data-paused={paused}>
      <Horizon paused={paused} />
      <div className="welcome-content">
        <div className="welcome-brand">
          <div className="wordmark">ResearchPilot</div>
          <button
            aria-label={paused ? "Play animation" : "Pause animation"}
            onClick={() => pause(!paused)}
          >
            {paused ? <Play size={14} /> : <Pause size={14} />}
          </button>
        </div>
        <svg
          className="research-orbit"
          aria-hidden="true"
          viewBox="0 0 280 280"
        >
          <g className="orbit-dial">
            {Array.from({ length: 72 }, (_, i) => (
              <path
                key={i}
                d={i % 6 === 0 ? "M140 4v10" : "M140 4v4"}
                transform={`rotate(${i * 5} 140 140)`}
                stroke="currentColor"
                opacity={i % 6 === 0 ? 0.9 : 0.4}
              />
            ))}
          </g>
          <circle
            r="105"
            cx="140"
            cy="140"
            stroke="currentColor"
            strokeDasharray="2 9"
            opacity=".55"
            fill="none"
          />
          <g key={step} className="scene-path">
            <path
              d={
                [
                  "M10 164 Q 144 165 226 41",
                  "M34 64 Q 131 196 273 151",
                  "M72 226 Q 155 172 186 17",
                ][step]
              }
              fill="none"
              stroke="currentColor"
              pathLength="1"
            />
          </g>
        </svg>
        <div className="walkthrough" aria-live="polite">
          <div key={step}>
            <div className="scene-index">
              0{step + 1} &nbsp; / &nbsp; {steps[step][0]}
            </div>
            <h1>{steps[step][1]}</h1>
            <p>{steps[step][2]}</p>
          </div>
          {create && (
            <button className="button primary" onClick={create}>
              Create a project <ArrowRight size={17} />
            </button>
          )}
        </div>
        <div
          className="steps"
          role="group"
          aria-label="How ResearchPilot works"
        >
          {steps.map(([label], i) => (
            <button
              key={label}
              aria-pressed={step === i}
              onClick={() => select(i)}
            >
              <small>0{i + 1}</small>
              {label}
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}
