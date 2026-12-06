# Repository cleanup log

| Date | What | Why | Record |
|---|---|---|---|
| 2026-11-26 | Raw coding-agent session logs (`agent-session.jsonl`, `conversation-export.jsonl`) | Not needed in a public course repository | [session-log-removal.json](../../milestones/M5_evaluation/evidence/session-log-removal.json) |
| 2026-12-06 | Four remaining raw agent conversation exports in M4 evidence, the M4 export index, both `*_failed_parallel_attempt` run folders (no model output), a stray PowerPoint lock file | M5 feedback: remove session exports and failed-attempt folders | [2026-12-06_manifest.json](2026-12-06_manifest.json) |

Removed files are archived outside the repository by the member who removed them; each manifest lists path, size and SHA-256 so the archive can be verified. Removal from the working tree does **not** remove the files from git history; a history rewrite needs the whole team's agreement and is tracked separately.
