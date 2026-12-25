import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  AudioLines,
  Languages,
  Mic,
  Square,
  Copy,
} from "lucide-react";
import { Modal } from "./ui";
import { post } from "./api";
import { errorMessage } from "./utils";

type VoiceInput = {
  lang: string;
  interimResults: boolean;
  start(): void;
  abort(): void;
  onresult: (event: {
    results: ArrayLike<ArrayLike<{ transcript: string }>>;
  }) => void;
  onend: () => void;
  onerror: (event: { error: string }) => void;
};
type Recognizer = new () => VoiceInput;
const browser = window as Window & {
  SpeechRecognition?: Recognizer;
  webkitSpeechRecognition?: Recognizer;
};
const Speech = browser.SpeechRecognition || browser.webkitSpeechRecognition;
import { useSpeaker, locales as languages } from "./voice";
type Language = string;
type Tool = { to: string; name: string };
export type Intent = {
  action: "open" | "search" | "unknown" | "translation";
  text: string;
};
const shortcuts: Record<string, string> = {
  "open library": "library",
  library: "library",
  "upload pdf": "upload",
  "new project": "project",
  "new investigation": "run",
  "show evidence": "evidence",
  home: "overview",
  "shared evidence replay": "supervisor",
  "open replay": "supervisor",
  "check citations": "audit",
  "review claims": "audit",
  "citation check": "audit",
  "find papers": "search",
};
const labels: Record<string, string> = {
  project: "New project",
  run: "New investigation",
  upload: "Upload PDF",
  audit: "Citation check",
  search: "Find literature",
};
function parse(input: string, nav: Tool[]): Intent | undefined {
  const value = input.trim().replace(/[.!?]+$/, "");
  const key = value.toLowerCase();
  const name = key.replace(/^(open|show|go to|take me to) (the )?/, "");
  const tool = nav.find(
    (t) => t.name.toLowerCase() === name || t.to.slice(1) === name,
  );
  const target = Object.hasOwn(shortcuts, key)
    ? shortcuts[key]
    : tool?.to === "/"
      ? "overview"
      : tool?.to.slice(1);
  if (target) return { action: "open", text: target };
  const query = value.match(
    /^(?:find papers (?:about|on)|search (?:for )?|look up)\s*(.+)$/i,
  );
  if (query) return { action: "search", text: query[1].slice(0, 500) };
}

export function Assistant({
  nav,
  selection,
  ready,
  close,
  apply,
}: {
  nav: Tool[];
  selection: string;
  ready: boolean;
  close: () => void;
  apply: (intent: Intent) => void;
}) {
  const [mode, change] = useState<"command" | "translate">(
    selection ? "translate" : "command",
  );
  const speaker = useSpeaker();
  const [input, set] = useState(selection);
  const [source, from] = useState<Language>("English");
  const [language, to] = useState<Language>("Spanish");
  const [result, show] = useState<Intent | null>(null);
  const [busy, wait] = useState(false);
  const [active, listen] = useState(false);
  const [error, fail] = useState("");
  const [copied, copy] = useState(false);
  const recognition = useRef<VoiceInput | null>(null);
  useEffect(
    () => () => {
      const recorder = recognition.current;
      recognition.current = null;
      recorder?.abort();
    },
    [],
  );
  function update(value: string) {
    set(value);
    fail("");
    show(null);
    copy(false);
  }
  function record() {
    speaker.stop();
    if (!Speech) return;
    if (recognition.current) {
      recognition.current.abort();
      recognition.current = null;
      listen(false);
      return;
    }
    fail("");
    show(null);
    let recorder: VoiceInput;
    try {
      recorder = new Speech();
    } catch {
      fail("Microphone unavailable. You can type instead.");
      return;
    }
    recorder.lang = languages[source];
    recorder.interimResults = false;
    recorder.onresult = (e) => {
      if (recognition.current === recorder)
        update(e.results[0][0].transcript.slice(0, 2000));
    };
    recorder.onerror = (e) => {
      if (recognition.current === recorder && e.error !== "aborted")
        fail(
          e.error === "not-allowed"
            ? "Allow microphone access in your browser or type instead."
            : "No speech captured. Try again or type below.",
        );
    };
    recorder.onend = () => {
      if (recognition.current === recorder) {
        recognition.current = null;
        listen(false);
      }
    };
    try {
      recognition.current = recorder;
      listen(true);
      recorder.start();
    } catch {
      recognition.current = null;
      listen(false);
      fail("Microphone unavailable. You can type instead.");
    }
  }
  const title = (intent: Intent) =>
    intent.action === "search"
      ? "Find papers on “" + intent.text.slice(0, 500) + "”"
      : nav.find(
          (t) =>
            t.to === (intent.text === "overview" ? "/" : "/" + intent.text),
        )?.name ||
        (Object.hasOwn(labels, intent.text) ? labels[intent.text] : "");
  async function submit() {
    if (!input.trim() || busy || active) return;
    fail("");
    show(null);
    wait(true);
    copy(false);
    try {
      const answer =
        (mode === "command" ? parse(input, nav) : undefined) ??
        (await post<Intent>("/assistant", {
          mode,
          text: input.trim(),
          language,
        }));
      if (
        answer.action === "unknown" ||
        (answer.action !== "translation" && !title(answer))
      )
        fail(
          "Try a screen name or a paper search. Approval, sharing and account changes require manual input.",
        );
      else if (
        answer.action !== "translation" &&
        !ready &&
        answer.text !== "project"
      )
        fail("Create a project before using this tool.");
      else {
        show(answer);
        speaker.speak(
          answer.action === "translation"
            ? answer.text
            : "Ready to open " + title(answer),
          answer.action === "translation" ? language : "English",
        );
      }
    } catch (e) {
      fail(errorMessage(e));
    } finally {
      wait(false);
    }
  }
  const options = Object.keys(languages).map((l) => (
    <option key={l}>{l}</option>
  ));
  return (
    <Modal title="Research assistant" onClose={close}>
      <div className="assistant-pane">
        {speaker.control}
        {speaker.available && result && (
          <button
            className="text-link"
            onClick={() =>
              speaker.speak(
                result.action === "translation" ? result.text : title(result),
                result.action === "translation" ? language : "English",
                undefined,
                true,
              )
            }
          >
            Read reply aloud
          </button>
        )}
        <div className="mode-switch">
          {(["command", "translate"] as const).map((m) => (
            <button
              key={m}
              disabled={busy || active}
              aria-pressed={mode === m}
              onClick={() => {
                change(m);
                update(input);
              }}
            >
              {m === "command" ? (
                <AudioLines size={16} />
              ) : (
                <Languages size={16} />
              )}
              {m === "command" ? "Command" : "Translate"}
            </button>
          ))}
        </div>
        <div className="language-pair">
          <label>
            Voice language
            <select
              value={source}
              disabled={active || busy}
              onChange={(e) => from(e.target.value as Language)}
            >
              {options}
            </select>
          </label>
          {mode === "translate" && (
            <label>
              Translate into
              <select
                value={language}
                disabled={busy}
                onChange={(e) => {
                  to(e.target.value as Language);
                  update(input);
                }}
              >
                {options}
              </select>
            </label>
          )}
        </div>
        <div className="voice-entry">
          <textarea
            data-initial-focus
            dir="auto"
            aria-label="Assistant input"
            disabled={busy || active}
            rows={3}
            maxLength={2000}
            value={input}
            onChange={(e) => update(e.target.value)}
            placeholder={
              active
                ? "Listening…"
                : mode === "command"
                  ? "Try “Find papers on battery recycling”"
                  : "Paste a passage or dictate it…"
            }
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault();
                void submit();
              }
            }}
          />
          {Speech && (
            <button
              className="mic"
              disabled={busy}
              aria-label={active ? "Stop listening" : "Start listening"}
              aria-pressed={active}
              onClick={record}
            >
              {active ? <Square size={16} /> : <Mic size={18} />}
            </button>
          )}
        </div>
        <small>
          {Speech
            ? "Tap the mic to dictate. Your browser may send audio to its speech service."
            : "Voice input is unavailable in this browser. Type your request instead."}{" "}
          Translation and unmatched commands send this text to NVIDIA.
        </small>
        {mode === "command" && (
          <div className="hints">
            {(ready
              ? [
                  "Check citations",
                  "Open library",
                  "Upload PDF",
                  "New investigation",
                ]
              : ["New project"]
            ).map((t) => (
              <button
                disabled={active || busy}
                key={t}
                onClick={() => update(t)}
              >
                {t}
              </button>
            ))}
          </div>
        )}
        {error && <p role="alert">{error}</p>}
        {result?.action === "translation" ? (
          <div className="translation" aria-live="polite">
            <p dir="auto">{result.text}</p>
            <button
              className="text-link"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(result.text);
                  copy(true);
                } catch {
                  fail("Select and copy the translation manually.");
                }
              }}
            >
              <Copy size={15} />
              {copied ? "Copied" : "Copy translation"}
            </button>
            <small>
              Check technical terms against the original before citing.
            </small>
          </div>
        ) : result ? (
          <button
            aria-live="polite"
            className="button primary"
            disabled={active}
            onClick={() => apply(result)}
          >
            {title(result)} <ArrowRight size={16} />
          </button>
        ) : (
          <button
            className="button primary"
            disabled={!input.trim() || busy || active}
            onClick={submit}
          >
            {busy
              ? "Working…"
              : mode === "command"
                ? "Preview command"
                : "Translate text"}
          </button>
        )}
      </div>
    </Modal>
  );
}
