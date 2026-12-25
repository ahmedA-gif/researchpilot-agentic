# Research Studio

Open **Research studio** inside a project. Import a PDF or a searchable abstract from the library first. Select an individual paper when the question only concerns that paper.

| Tool | How to use it | What to check |
| --- | --- | --- |
| Research Copilot Live | Ask a question from the reader. Enable spoken replies and optionally send after dictation. Replay or stop at any time. | The browser reads the completed turn and first quotation. Word tracking needs speech boundary events. PDF overlays require a unique match. |
| Scientific Claim Firewall | Paste up to 20 sentences or load the latest saved manuscript. Insert linked annotations in Manuscripts first. | A passage ID restricts retrieval. Numbered references alone cannot identify a passage. Inspect missing qualifiers and opposing evidence. |
| Thesis Defense Simulator | Choose a methods, findings or decisions examiner. Submit a reply to receive feedback and another question. | Four previous turns accompany follow-ups. Feedback is practice for discussion with a human examiner. |
| Research Time Machine | Play the publication sequence or scrub to a second paper and compare it with the selected reference. | Direct conflict requires quotations from both papers and a separate scope and opposition check. |
| Research Opportunity Radar | Choose a research gap and ask for a baseline, feasibility assessment and falsification test. | Optional public keywords query Hugging Face. Confirm dataset access, licensing and novelty independently. |
| Reproducibility Detective | Select a paper and request a replication audit. | Retrieval samples up to ten passages. Details absent from these may appear in appendices. |
| Paper-to-Presentation Studio | Generate one audited finding at a time or reuse supported firewall findings. Edit, reorder and save up to 16 slides plus a cover. | Arrow keys navigate and Escape exits. PowerPoint includes editable text, a source diagram, notes and fade transitions. Notes include quotes. Anyone with the file can read them. Paper links require project access. |
| Personal Research Twin | Enter goals, allow one analysis and edit the suggestion. Approve explicitly to guide later runs. | Clearing the active profile retains prior revisions. |
| Supervisor Workspace | Invite editors and supervisors through Research Team. Set deadlines, submit revisions, leave feedback and close milestones. | Room participants see shared milestone text. Private library contents stay separate. Invitations are bearer links and can be revoked. |
| 3D Knowledge Universe | Drag or use arrow keys, change zoom and select a node to inspect connected research. | The view shows up to 130 nodes. Author names are grouped by normalized spelling. |

## Evidence and privacy

The studio sends selected text to the configured NVIDIA service and saves turns with their run IDs. A located quotation establishes that the text appears in the source. Only the firewall and slide generator require assertion coverage and a separate model audit for a supported result. Review the sources before publication. A new deck revision checks the cited text again. Edits to exported files are outside the audit.

Voice input and speech synthesis depend on browser support, permission and installed languages. Browser speech providers may process audio. Text input remains available. The assistant previews navigation, translations and searches. Voice commands cannot grant approvals or execute experiments.

Literature Monitor can scan a saved watch through the worker or hosted cron. Review new matches in the inbox, save or dismiss them and restore items to unread. Match counts reflect overlapping terms, not evidence quality.

## Validation

Run `uv run pytest -q --check-api-routes`, `npm run build` and `npm run test:e2e`. Backend tests use a deterministic model adapter. Browser tests simulate recognition, narration and turn responses and inspect the actual generated PowerPoint archive. Neither suite establishes scientific accuracy or covers the acoustic quality of installed voices.

## Shared Evidence Replay

Open **Supervisor Workspace** from Research Studio, or expand the replay in Research Team, Shared Collections or Review Requests. People with a room invitation use the same player. Playback is local to each viewer. A room refresh adds shared events without synchronizing anyone else's playhead.

1. Choose **hypothesis** under Activity and write the proposed change. Editors and supervisors can contribute. A supervisor or owner can choose **decision** and use **Builds on** to link an earlier hypothesis, finding or decision.
2. To publish an audited statement, first share the relevant paper titles in Shared Collections. The owner opens **Share evidence or create an AI recap**, previews a supported Claim Firewall or presentation finding, and confirms publication. All participants receive the statement and quoted passages. Private source files stay in the owner's project.
3. Play the timeline at 0.5× to 2×, filter by type, drag the position control, or select a chapter. Open focus mode for discussion. Press Escape to exit. Revisions can be compared with the previous submission on that milestone. Independent reviews enter replay only after resolution.
4. The owner can generate a private recap from up to 24 recent shared events. Event text is limited to the first 1,500 characters each. This sends selected shared content to NVIDIA. The drafting model proposes a narrative and a follow-up question. The server locates quotes from at least two events and preserves short decision records. A second model call audits the narrative against the linked text. One retry is allowed before withholding an unsupported draft.
5. Check the draft before sharing. Only the owner can approve it. New events invalidate older drafts. Quotation buttons return to the original event. The recap summarizes a discussion and cannot verify a scientific result or approve an experiment.

Room contributions persist in project history. Never post sensitive material to a room unless everyone with a valid invitation may read it. Revoking an invitation blocks later requests. It cannot erase material already read or copied.
