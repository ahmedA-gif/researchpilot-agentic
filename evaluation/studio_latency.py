"""Reproducible warm retrieval probe. No external model, cached query vectors only."""

import json
import math
import random
import time

from sqlalchemy import create_engine, insert
from sqlalchemy.orm import Session

from backend.config import settings
from backend.db import Base, Chunk, Document, Project
from backend.sources import retrieve


def benchmark(size=1500, dimension=2048, probes=40):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    rng = random.Random(451)

    def vector():
        return [round(rng.uniform(-1, 1), 6) for _ in range(dimension)]

    results = {
        "passages": size,
        "dimension": dimension,
        "probes": probes,
        "environment": "synthetic in-memory SQLite, one client, query vector provided",
    }
    with Session(engine) as db:
        db.add(Project(id="project", name="test"))
        db.flush()
        db.add(Document(id="doc", project_id="project", title="test", fingerprint="test"))
        db.flush()
        for i in range(0, size, 50):
            db.execute(
                insert(Chunk),
                [
                    {
                        "id": str(j),
                        "document_id": "doc",
                        "project_id": "project",
                        "text": ("Evaluation of retrieval accuracy across dataset" + str(j % 20) + " ") * 15,
                        "embedding_model": settings.model_embed,
                        "embedding": vector(),
                    }
                    for j in range(i, min(size, i + 50))
                ],
            )
        db.commit()
        queries = [vector() for _ in range(probes + 1)]
        for strategy in ("lexical", "dense", "hybrid"):
            durations = []
            for i, query in enumerate(queries):
                start = time.perf_counter()
                metrics = {}
                rows = retrieve(
                    db,
                    "project",
                    f"retrieval dataset{i % 20}",
                    query_vector=query if strategy != "lexical" else None,
                    strategy=strategy,
                    metrics=metrics,
                )
                elapsed = 1000 * (time.perf_counter() - start)
                assert len(rows) == 10 and metrics["strategy"] == strategy
                durations.append(elapsed)
            results[strategy] = {
                "cold_or_first_ms": round(durations[0], 2),
                "warm_p95_ms": round(sorted(durations[1:])[math.ceil(0.95 * probes) - 1], 2),
            }
    engine.dispose()
    return results


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
