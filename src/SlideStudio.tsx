import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { Tools } from "./Studio";
import { useWorkspace } from "./workspace";
import { objects, text, type Artifact } from "./types";
import { Note } from "./ui";

type Slide = { source: string; heading: string; note: string };
const refs = (row: Artifact) => objects(row.body.refs);
function sourceLink(id: string, ref: Record<string, unknown>) {
  return (
    location.origin +
    "/reader?project=" +
    encodeURIComponent(id) +
    "&paper=" +
    encodeURIComponent(text(ref.paper)) +
    "&page=" +
    (Number(ref.page) || 1)
  );
}
async function download(
  project: string,
  title: string,
  slides: Slide[],
  verified: Artifact[],
) {
  const [{ default: PowerPoint }, { default: Zip }] = await Promise.all([
    import("pptxgenjs"),
    import("jszip"),
  ]);
  const deck = new PowerPoint();
  deck.layout = "LAYOUT_WIDE";
  deck.title = title;
  deck.author = "ResearchPilot";
  const navy = "092C36",
    gold = "FFC77F",
    mint = "95E1CE",
    paper = "FCFBF6";
  const cover = deck.addSlide();
  cover.background = { color: navy };
  cover.addText("RESEARCHPILOT    /    RESEARCH BRIEF", {
    x: 0.8,
    y: 0.68,
    w: 10,
    h: 0.4,
    fontSize: 14,
    bold: true,
    color: mint,
  });
  cover.addText(title, {
    x: 0.75,
    y: 1.5,
    w: 11.6,
    h: 3.1,
    color: paper,
    fontFace: "Georgia",
    fontSize: 50,
    fit: "shrink",
  });
  cover.addText(
    slides.length +
      " audited findings     /     " +
      new Set(
        slides.flatMap((s) =>
          refs(verified.find((v) => v.id === s.source)!).map((r) => r.paper),
        ),
      ).size +
      " sources",
    { x: 0.8, y: 5.95, w: 11, h: 0.6, fontSize: 21, color: gold },
  );
  for (const [index, item] of slides.entries()) {
    const row = verified.find((v) => v.id === item.source)!;
    const evidence = refs(row);
    const slide = deck.addSlide();
    slide.background = { color: paper };
    slide.addText("FINDING    /    " + String(index + 1).padStart(2, "0"), {
      x: 0.65,
      y: 0.35,
      w: 5,
      h: 0.4,
      fontSize: 13,
      bold: true,
      color: "176452",
    });
    slide.addText(item.heading, {
      x: 0.6,
      y: 0.86,
      w: 12.1,
      h: 1.35,
      fontSize: 32,
      fontFace: "Georgia",
      color: navy,
      fit: "shrink",
    });
    slide.addText(text(row.body.answer), {
      x: 0.63,
      y: 2.3,
      w: 12,
      h: 1.68,
      fontSize: 24,
      color: navy,
      fit: "shrink",
    });
    const papers = Array.from(
      new Map(evidence.map((v) => [v.paper, v])).values(),
    );
    const width = 8.3 / papers.length;
    papers.forEach((ref, i) => {
      const x = 0.7 + width * i;
      slide.addShape(deck.ShapeType.roundRect, {
        x,
        y: 4.55,
        w: width - 0.15,
        h: 1.13,
        fill: { color: navy },
        line: { transparency: 100 },
      });
      slide.addText(
        text(ref.title).slice(0, 75) +
          " · " +
          (ref.page ? "p. " + ref.page : "abstract"),
        {
          x: x + 0.07,
          y: 4.63,
          w: width - 0.29,
          h: 0.95,
          fontSize: 13,
          fit: "shrink",
          color: paper,
          hyperlink: { url: sourceLink(project, ref) },
        },
      );
    });
    slide.addShape(deck.ShapeType.rightArrow, {
      x: 9.1,
      y: 4.9,
      w: 0.7,
      h: 0.4,
      fill: { color: "287965" },
      line: { transparency: 100 },
    });
    slide.addText("Audited statement", {
      x: 10,
      y: 4.55,
      w: 2.58,
      h: 1.13,
      align: "center",
      bold: true,
      fontSize: 15,
      color: navy,
      fill: { color: mint },
    });
    slide.addText("Source links require access to the project.", {
      x: 0.65,
      y: 6.05,
      w: 12,
      h: 0.95,
      fontSize: 15,
      color: "39545D",
      fit: "shrink",
    });
    slide.addNotes(
      (item.note ? item.note + "\n\n" : "") +
        evidence
          .map(
            (v) =>
              text(v.title) +
              " — " +
              text(v.quote) +
              " " +
              sourceLink(project, v),
          )
          .join("\n"),
    );
  }
  const zip = await Zip.loadAsync(
    (await deck.write({ outputType: "arraybuffer" })) as ArrayBuffer,
  );
  for (const path of Object.keys(zip.files).filter((n) =>
    /^ppt\/slides\/slide\d+\.xml$/.test(n),
  )) {
    const xml = await zip.file(path)!.async("string");
    zip.file(
      path,
      xml.replace(
        /(<\/p:clrMapOvr>|<p:clrMapOvr\s*\/>)/,
        '$1<p:transition spd="med"><p:fade/></p:transition>',
      ),
    );
  }
  const href = URL.createObjectURL(
    await zip.generateAsync({
      type: "blob",
      mimeType:
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }),
  );
  const link = document.createElement("a");
  link.href = href;
  link.download = "ResearchPilot-brief.pptx";
  link.click();
  setTimeout(() => URL.revokeObjectURL(href), 30000);
}
export function SlideStudio({ tools }: { tools: Tools }) {
  const { snapshot: s, projectId } = useWorkspace();
  const saved = tools.all("deck")[0];
  const [title, rename] = useState(
    text(saved?.body.title, s.project.name.slice(0, 140)),
  );
  const [base, revision] = useState(saved?.id || null);
  const [slides, set] = useState<Slide[]>(
    objects(saved?.body.slides).map((v) => ({
      heading: text(v.heading),
      source: text(v.source),
      note: text(v.note),
    })),
  );
  const [index, go] = useState(0);
  const [full, present] = useState(false);
  const [paper, select] = useState(s.documents[0]?.id || "");
  const [focus, ask] = useState("Extract the central reported finding.");
  const [error, fail] = useState("");
  const [saving, save] = useState(false);
  const turns = tools
    .all("session_turn")
    .filter((r) => ["firewall", "deck"].includes(text(r.body.task)));
  const verified = turns.filter(
    (v) => v.body.status === "supported" && refs(v).length,
  );
  const item = slides[index - 1],
    row = verified.find((v) => v.id === item?.source);
  const selected = item ? refsIfAvailable(row) : [];
  function refsIfAvailable(r?: Artifact) {
    return r ? refs(r) : [];
  }
  function add(row: Artifact) {
    if (slides.length >= 16 || slides.some((s) => s.source === row.id)) return;
    set([
      ...slides,
      {
        source: row.id,
        heading:
          row.body.task === "deck"
            ? text(row.body.title).slice(0, 120)
            : "Finding " + (slides.length + 1),
        note: "",
      },
    ]);
    go(slides.length + 1);
  }
  function move(delta: number) {
    const target = index + delta;
    if (!item || target < 1 || target > slides.length) return;
    const copy = slides.slice();
    copy.splice(index - 1, 1);
    copy.splice(target - 1, 0, item);
    set(copy);
    go(target);
  }
  async function persist(exportFile = false) {
    save(true);
    fail("");
    try {
      const latest = await tools.save(
        "deck",
        { title, slides, base },
        "Deck revision saved",
      );
      if (latest) {
        revision(latest.id);
        if (exportFile) await download(projectId, title, slides, verified);
      }
    } catch {
      fail("PowerPoint export failed. The saved version remains available.");
    } finally {
      save(false);
    }
  }
  useEffect(() => {
    if (!full) return;
    function key(e: KeyboardEvent) {
      if (e.key === "Escape") present(false);
      if (e.key === "ArrowRight") go((i) => Math.min(i + 1, slides.length));
      if (e.key === "ArrowLeft") go((i) => Math.max(i - 1, 0));
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [full, slides.length]);
  const disabled =
    tools.busy ||
    saving ||
    !title.trim() ||
    !slides.length ||
    slides.some(
      (v) => !v.heading.trim() || !verified.some((r) => r.id === v.source),
    );
  return (
    <div className="deck-grid">
      <div className="sheet">
        <h2>Evidence library</h2>
        <label>
          Paper
          <select value={paper} onChange={(e) => select(e.target.value)}>
            {s.documents.map((d) => (
              <option key={d.id} value={d.id}>
                {d.title}
              </option>
            ))}
          </select>
        </label>
        <label>
          Slide focus
          <textarea value={focus} onChange={(e) => ask(e.target.value)} />
        </label>
        <button
          className="button primary"
          disabled={
            !paper ||
            focus.trim().length < 2 ||
            tools.busy ||
            slides.length >= 16
          }
          onClick={async () => {
            fail("");
            const r = await tools.save(
              "turn",
              { task: "deck", document: paper, prompt: focus },
              "Source checked",
            );
            if (r?.body.status === "supported") add(r);
            else if (r) fail("Withheld. " + text(r.body.audit));
          }}
        >
          Generate audited slide
        </button>
        {error && <Note>{error}</Note>}
        <p>
          Only supported sentences from this tool or the{" "}
          <Link to="/firewall">claim firewall</Link> can enter the deck. Edit
          titles and notes independently. Recheck a changed finding.
        </p>
        {verified.map((v) => (
          <button
            className="turn-history"
            key={v.id}
            disabled={
              slides.some((s) => s.source === v.id) || slides.length >= 16
            }
            onClick={() => add(v)}
          >
            ＋ {text(v.body.answer).slice(0, 130)}
          </button>
        ))}
      </div>
      <div className="deck-work">
        <div className={full ? "present-mode" : "deck-stage"}>
          <div
            className={
              "slide-frame " + (item ? "finding-slide" : "cover-slide")
            }
            key={index}
          >
            <small>{item ? "EVIDENCE   /   " + index : "RESEARCH BRIEF"}</small>
            <h2>{item ? item.heading : title}</h2>
            {row ? (
              <>
                <p>{text(row.body.answer)}</p>
                <div className="proof-flow">
                  <div>
                    {[
                      ...new Map(selected.map((v) => [v.paper, v])).values(),
                    ].map((ref) => (
                      <a
                        key={text(ref.paper)}
                        target="_blank"
                        rel="noreferrer"
                        href={sourceLink(projectId, ref)}
                      >
                        {text(ref.title).slice(0, 54)} ·{" "}
                        {ref.page ? "p. " + ref.page : "Abstract"} ↗
                      </a>
                    ))}
                  </div>
                  <span>→</span>
                  <b>Audited statement</b>
                </div>
              </>
            ) : (
              <p>{slides.length} audited findings</p>
            )}
          </div>
          <div className="row">
            <button
              className="button"
              disabled={!index}
              onClick={() => go(index - 1)}
            >
              Previous
            </button>
            {index + 1} / {slides.length + 1}
            <button
              className="button"
              disabled={index === slides.length}
              onClick={() => go(index + 1)}
            >
              Next
            </button>
            <button
              className="button"
              disabled={!full && disabled}
              onClick={() => present(!full)}
            >
              {full ? "Exit presentation" : "Present"}
            </button>
          </div>
        </div>
        <div className="sheet">
          <label>
            Deck title
            <input
              maxLength={140}
              value={title}
              onChange={(e) => rename(e.target.value)}
            />
          </label>
          {item && (
            <>
              <label>
                Slide heading
                <input
                  maxLength={120}
                  value={item.heading}
                  onChange={(e) =>
                    set(
                      slides.map((v) =>
                        v === item ? { ...v, heading: e.target.value } : v,
                      ),
                    )
                  }
                />
              </label>
              <label>
                Presenter note
                <textarea
                  maxLength={300}
                  value={item.note}
                  onChange={(e) =>
                    set(
                      slides.map((v) =>
                        v === item ? { ...v, note: e.target.value } : v,
                      ),
                    )
                  }
                />
              </label>
              <div className="row">
                <button
                  className="text-link"
                  disabled={index <= 1}
                  onClick={() => move(-1)}
                >
                  Move earlier
                </button>
                <button
                  className="text-link"
                  disabled={index >= slides.length}
                  onClick={() => move(1)}
                >
                  Move later
                </button>
                <button
                  className="text-link"
                  onClick={() => {
                    set(slides.filter((v) => v !== item));
                    go(index - 1);
                  }}
                >
                  Remove slide
                </button>
              </div>
            </>
          )}
          <div className="row">
            <button
              className="button"
              disabled={disabled}
              onClick={() => persist()}
            >
              Save deck
            </button>
            <button
              className="button primary"
              disabled={disabled}
              onClick={() => persist(true)}
            >
              Export PowerPoint
            </button>
          </div>
          <small>
            Export includes quotations in notes. Private links require project
            access. Edits made in PowerPoint are outside the audit.
          </small>
        </div>
      </div>
    </div>
  );
}
