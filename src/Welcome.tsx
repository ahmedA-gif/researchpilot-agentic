import { useState } from "react";
import { ArrowRight } from "lucide-react";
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
  const [step, select] = useState(0);
  return (
    <section className="welcome">
      <Horizon />
      <div className="welcome-content">
        <div className="wordmark">ResearchPilot</div>
        <div className="walkthrough" aria-live="polite">
          <div key={step}>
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
