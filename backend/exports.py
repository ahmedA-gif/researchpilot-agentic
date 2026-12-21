"""Portable exports built from a fixed ledger snapshot, without further generation."""
import io
import json
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from sqlalchemy import select

from .db import Chunk, Document, Record


def _bib_escape(text):
    replacements = {'\\': '\\textbackslash{}', '{': '\\{', '}': '\\}', '%': '\\%', '&': '\\&', '_': '\\_', '#': '\\#', '$': '\\$'}
    return ''.join(replacements.get(c, c) for c in str(text))


def bibliography(db, artifact):
    query = select(Document).where(Document.project_id == artifact.project_id)
    evidence_ids = artifact.body.get('evidence_ids')
    if evidence_ids is not None:
        query = query.where(Document.id.in_(select(Chunk.document_id).where(
            Chunk.project_id == artifact.project_id, Chunk.id.in_(evidence_ids),
        )))
    documents = db.scalars(query.order_by(Document.title)).all()
    entries = []
    for doc in documents:
        entries.append('@misc{' + re.sub(r'[^a-zA-Z0-9]', '', doc.id) + ',\n' + '\n'.join(f'  {key} = {{{_bib_escape(value)}}},' for key, value in [('title', doc.title), ('author', ' and '.join(doc.authors)), ('year', doc.year), ('url', doc.url), ('doi', doc.doi.removeprefix('https://doi.org/'))] if value) + '\n}')
    return '\n\n'.join(entries)


def artifact_markdown(artifact):
    body = artifact.body
    if body.get('markdown'):
        return body['markdown']
    title = body.get('title') or body.get('hypothesis') or artifact.kind.title()
    lines = [f'# {title}', '']
    for key, value in body.items():
        if key in {'title', 'markdown'}:
            continue
        lines += [f'## {key.replace("_", " ").title()}', '']
        if isinstance(value, list):
            lines += [f'- {item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)}' for item in value]
        elif isinstance(value, dict):
            lines += ['```json', json.dumps(value, indent=2, ensure_ascii=False), '```']
        else:
            lines.append(str(value))
        lines.append('')
    return '\n'.join(lines)


def pdf_bytes(markdown, title):
    output = io.BytesIO()
    styles = getSampleStyleSheet()
    styles['BodyText'].fontSize = 10
    styles['BodyText'].leading = 15
    styles['BodyText'].textColor = colors.HexColor('#263b35')
    story = []
    for line in markdown.splitlines():
        if not line.strip() or line.startswith('```'):
            story.append(Spacer(1, 5))
            continue
        level = len(line) - len(line.lstrip('#'))
        style = styles['Title'] if level == 1 else styles['Heading2'] if level else styles['BodyText']
        content = line.lstrip('#').strip() if level else line
        story.append(Paragraph(escape(content), style))
    SimpleDocTemplate(output, title=title, author='ResearchPilot', rightMargin=.75 * inch, leftMargin=.75 * inch, topMargin=.7 * inch, bottomMargin=.7 * inch).build(story)
    return output.getvalue()


def render_artifact(db, project_id, artifact_id, format='json'):
    artifact = db.get(Record, artifact_id)
    if not artifact or artifact.project_id != project_id:
        raise ValueError('Artifact not found in this project.')
    if artifact.kind == 'handoff':
        if format != 'json':
            raise ValueError('Agent handoffs are available as JSON.')
        from .handoffs import public_message
        return json.dumps(public_message(artifact), indent=2).encode(), 'application/json', 'agent-handoff.json'
    title = artifact.body.get('title') or artifact.kind
    filename = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')[:70] or 'researchpilot'
    if format == 'json':
        payload = {'id': artifact.id, 'kind': artifact.kind, 'created': artifact.created, 'run_id': artifact.run_id, 'supersedes': artifact.supersedes, 'body': artifact.body}
        return json.dumps(payload, ensure_ascii=False, indent=2).encode(), 'application/json', filename + '.json'
    if format in {'bib', 'bibtex'}:
        return bibliography(db, artifact).encode(), 'application/x-bibtex', 'references.bib' if artifact.kind == 'draft' else filename + '.bib'
    markdown = artifact_markdown(artifact)
    if format in {'md', 'markdown'}:
        return markdown.encode(), 'text/markdown; charset=utf-8', filename + '.md'
    if format == 'pdf':
        return pdf_bytes(markdown, title), 'application/pdf', filename + '.pdf'
    raise ValueError('Supported export formats: json, md, bib, pdf.')
