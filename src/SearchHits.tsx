import { useWorkspace } from "./workspace";
export type LocationMatch = {
  start: number;
  end: number;
  quote: string;
  matched: string[];
  total: number;
};
export type Hits = {
  query: string;
  metrics: { total_ms: number; query_cache_hit: boolean; strategy: string };
  items: {
    id: string;
    document: string;
    page: number;
    text: string;
    location: LocationMatch | null;
  }[];
};

export function SearchHits({
  result,
  onSelect,
}: {
  result: Hits;
  onSelect?: () => void;
}) {
  const { snapshot, inspectClaim } = useWorkspace();
  if (!result.items.length)
    return (
      <p>
        No matching library passages. Try a specific method, dataset or outcome,
        or add a full-text PDF.
      </p>
    );
  const papers = new Map<string, Hits["items"]>();
  for (const hit of result.items)
    papers.set(hit.document, [...(papers.get(hit.document) || []), hit]);
  return (
    <section className="paper-hits" aria-label="Library matches">
      <p>
        {papers.size} {papers.size === 1 ? "paper" : "papers"} ·{" "}
        {result.items.length} passages · {result.metrics.strategy} ·{" "}
        {result.metrics.total_ms} ms{" "}
        {result.metrics.query_cache_hit ? "· cached query" : ""}
      </p>
      {[...papers].map(([key, hits]) => {
        const paper = snapshot.documents.find((d) => d.id === key);
        return (
          <article className="entry" key={key}>
            <h3>{paper?.title || "Library source"}</h3>
            {hits.map((hit) => {
              const pos = hit.location;
              return (
                <div key={hit.id} className="query-hit">
                  <button
                    className="text-link"
                    onClick={() => {
                      onSelect?.();
                      inspectClaim({
                        id: hit.id,
                        created: 0,
                        kind: "search",
                        body: {
                          statement: result.query,
                          source_title: paper?.title,
                          evidence_ids: [hit.id],
                          quote: pos?.quote,
                          location: pos,
                          status: pos ? "Search match" : "Related passage",
                        },
                      });
                    }}
                  >
                    {hit.page ? "Open PDF · page " + hit.page : "Open abstract"}{" "}
                    {pos
                      ? "· " + pos.matched.length + "/" + pos.total + " terms"
                      : "· semantic similarity"}{" "}
                    ↗
                  </button>
                  <p>
                    {pos ? (
                      <mark key={result.query} className="source-quote">
                        {pos.quote}
                      </mark>
                    ) : (
                      hit.text
                    )}
                  </p>
                </div>
              );
            })}
          </article>
        );
      })}
    </section>
  );
}
