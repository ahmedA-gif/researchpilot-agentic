import { useState, useEffect, useRef } from "react";
import { Mic, Square, Volume2, VolumeX } from "lucide-react";

export const locales: Record<string, string> = {
  English: "en-US",
  Spanish: "es-ES",
  French: "fr-FR",
  German: "de-DE",
  Portuguese: "pt-BR",
  Hindi: "hi-IN",
  Urdu: "ur-PK",
  Arabic: "ar-SA",
  Chinese: "zh-CN",
  Japanese: "ja-JP",
  Korean: "ko-KR",
  Italian: "it-IT",
  Turkish: "tr-TR",
  Bengali: "bn-IN",
};

export function useSpeaker() {
  const available =
    typeof window.speechSynthesis !== "undefined" &&
    typeof SpeechSynthesisUtterance !== "undefined";
  const [enabled, enable] = useState(
    available && localStorage.getItem("rp-speak") === "on",
  );
  const [speaking, set] = useState(false);
  const [warning, warn] = useState("");
  const active = useRef<SpeechSynthesisUtterance | null>(null);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (active.current) {
        active.current = null;
        window.speechSynthesis?.cancel();
      }
    };
  }, []);
  function stop() {
    active.current = null;
    window.speechSynthesis?.cancel();
    set(false);
  }
  function speak(
    value: string,
    lang = "en-US",
    boundary?: (offset: number) => void,
    force = false,
  ) {
    if (!mounted.current || !available || (!enabled && !force) || !value.trim())
      return;
    stop();
    warn("");
    const speech = new SpeechSynthesisUtterance(value);
    active.current = speech;
    speech.lang = locales[lang] || lang;
    const voices = speechSynthesis.getVoices();
    const matching =
      voices.find((v) => v.lang === speech.lang) ||
      voices.find((v) => v.lang.split("-")[0] === speech.lang.split("-")[0]);
    if (matching) speech.voice = matching;
    if (voices.length && !matching) {
      warn("No matching voice is installed. Use the text response.");
      active.current = null;
      return;
    }
    speech.onboundary = (e) => {
      if (active.current === speech) boundary?.(e.charIndex);
    };
    speech.onstart = () => {
      if (active.current === speech) set(true);
    };
    speech.onend = () => {
      if (active.current === speech) {
        active.current = null;
        set(false);
      }
    };
    speech.onerror = () => {
      if (active.current === speech) {
        active.current = null;
        set(false);
        warn("Voice unavailable. Try replay or use the written answer.");
      }
    };
    speechSynthesis.speak(speech);
  }
  const control = (
    <div className="voice-toggle">
      <button
        type="button"
        className="text-link"
        disabled={!available}
        aria-pressed={enabled}
        onClick={() => {
          stop();
          enable(!enabled);
          localStorage.setItem("rp-speak", enabled ? "off" : "on");
          if (!enabled) speak("Spoken replies on.", "en-US", undefined, true);
        }}
      >
        {enabled ? <Volume2 size={16} /> : <VolumeX size={16} />}
        {available
          ? enabled
            ? "Spoken replies on"
            : "Enable spoken replies"
          : "Text only in this browser"}
      </button>
      {speaking && (
        <button className="text-link" onClick={stop}>
          <Square size={14} />
          Stop speaking
        </button>
      )}
      {warning && <small role="status">{warning}</small>}
    </div>
  );
  return { speak, stop, control, speaking, available };
}

interface Recognizer {
  lang: string;
  start: () => void;
  abort: () => void;
  onresult: (e: {
    results: ArrayLike<ArrayLike<{ transcript: string }>>;
  }) => void;
  onerror: () => void;
  onend: () => void;
}
export function Dictate({
  lang,
  receive,
  stop,
}: {
  lang: string;
  receive: (v: string) => void;
  stop: () => void;
}) {
  const [on, set] = useState(false);
  const [error, fail] = useState(false);
  const ref = useRef<Recognizer | null>(null);
  const browser = window as unknown as Record<string, new () => Recognizer>;
  const Input = browser.SpeechRecognition || browser.webkitSpeechRecognition;
  useEffect(
    () => () => {
      const old = ref.current;
      ref.current = null;
      old?.abort();
    },
    [],
  );
  function toggle() {
    if (ref.current) {
      const old = ref.current;
      ref.current = null;
      old.abort();
      set(false);
      return;
    }
    try {
      stop();
      fail(false);
      const mic = new Input();
      ref.current = mic;
      mic.lang = locales[lang] || lang;
      mic.onresult = (e) => {
        if (ref.current === mic)
          receive(e.results[0][0].transcript.slice(0, 2000));
      };
      mic.onerror = () => {
        if (ref.current === mic) {
          fail(true);
          set(false);
          ref.current = null;
        }
      };
      mic.onend = () => {
        if (ref.current === mic) {
          set(false);
          ref.current = null;
        }
      };
      set(true);
      mic.start();
    } catch {
      fail(true);
      set(false);
      ref.current = null;
    }
  }
  return Input ? (
    <>
      <button className="button" aria-pressed={on} onClick={toggle}>
        <Mic size={15} />
        {on ? "Stop listening" : "Dictate"}
      </button>
      {error && <small>Microphone unavailable. Type instead.</small>}
    </>
  ) : (
    <small>Use text input in this browser.</small>
  );
}
