from sqlalchemy import select
from backend.db import Project, Document, Chunk, record, Session, init_db


PAPERS = [
    ('Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks', ['Patrick Lewis', 'Ethan Perez', 'Aleksandra Piktus'], 2020, 'NeurIPS', '2005.11401', 'Retrieval-augmented generation combines a retriever with a sequence-to-sequence model. This example note illustrates the evidence interface; import the paper to verify its findings.'),
    ('Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection', ['Akari Asai', 'Zeqiu Wu', 'Yizhong Wang'], 2023, 'ICLR', '2310.11511', 'Self-RAG investigates adaptive retrieval and reflection. This is an illustrative research note, not a quotation from the paper.'),
    ('Lost in the Middle: How Language Models Use Long Contexts', ['Nelson F. Liu', 'Kevin Lin', 'John Hewitt'], 2023, 'TACL', '2307.03172', 'The position of evidence within long contexts is a useful variable to investigate. This example note has not been checked against the original source.'),
    ('Corrective Retrieval Augmented Generation', ['Shi-Qi Yan', 'Jia-Chen Gu', 'Yun Zhu'], 2024, 'arXiv', '2401.15884', 'Retrieval quality assessment can inform subsequent retrieval actions. This example note demonstrates how candidate claims are displayed.'),
    ('From Local to Global: A Graph RAG Approach to Query-Focused Summarization', ['Darren Edge', 'Ha Trinh', 'Newman Cheng'], 2024, 'arXiv', '2404.16130', 'Graph-based retrieval is a candidate approach for synthesis across documents. This sample analysis requires source verification.'),
    ('Precise Zero-Shot Dense Retrieval without Relevance Labels', ['Luyu Gao', 'Xueguang Ma', 'Jimmy Lin'], 2022, 'ACL', '2212.10496', 'Hypothetical document embeddings are a retrieval strategy to compare with query embeddings. This is a sample workspace note.'),
]


def seed(db):
    if db.scalar(select(Project.id).limit(1)):
        return
    project = Project(id='example-project', name='Reliable retrieval, grounded answers', question='How can adaptive retrieval improve the reliability of research synthesis?', demo=False)
    db.add(project)
    db.flush()
    claims = []
    for i, (title, authors, year, source, arxiv, note) in enumerate(PAPERS):
        doc = Document(id=f'example-paper-{i}', project_id=project.id, title=title, authors=authors, year=year, source=source, url=f'https://arxiv.org/abs/{arxiv}', fingerprint=arxiv, status='example')
        db.add(doc)
        db.flush()
        chunk = Chunk(id=f'example-evidence-{i}', document_id=doc.id, project_id=project.id, text=note)
        db.add(chunk)
        claim = record(db, project.id, 'claim', {'statement': note.split('. This')[0] + '.', 'evidence_ids': [chunk.id], 'status': 'candidate', 'category': 'method' if i % 2 == 0 else 'finding', 'demo': True})
        claims.append(claim.id)
    for i, (title, description) in enumerate([
        ('When should a research agent retrieve again?', 'Compare adaptive retrieval policies under conflicting evidence, with equal token and tool budgets.'),
        ('Can a graph preserve scientific disagreement?', 'Measure whether source-linked graphs retain contradictory findings during cross-paper synthesis.'),
        ('What does verification actually cost?', 'Study the trade-off between citation support, verification latency, and model usage.')]):
        record(db, project.id, 'gap', {'title': title, 'description': description, 'claim_ids': claims[i:i+2], 'status': 'candidate', 'counter_query': title, 'counter_evidence': [], 'limitation': 'Illustrative hypothesis. A live counter-search has not been performed.', 'demo': True})
    record(db, project.id, 'report', {'title': 'A foundation for more reliable research', 'markdown': '# Reliable retrieval, grounded answers\n\nThis example workspace introduces the ResearchPilot workflow. All analysis here is illustrative, not a completed investigation.\n\n## Research direction\nCompare adaptive retrieval, evidence verification, and graph-based synthesis under a fixed resource budget.\n\n## Open questions\n- When does a second retrieval pass improve source support?\n- How should contradictory results remain visible?\n- What is the cost of independent verification?\n\n## Next step\nCreate a project, import source material, and start a live investigation after configuring NVIDIA access.', 'demo': True})
    db.commit()


if __name__ == '__main__':
    init_db()
    with Session() as db:
        seed(db)
