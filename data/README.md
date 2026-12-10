# Data

All project data is **synthetic** and committed elsewhere in the repository; nothing needs to be downloaded. This folder only receives locally generated files and is git-ignored apart from this README.

| What | Where |
|---|---|
| Three fictional businesses: knowledge packs, CRM seeds, scenarios, outbound cases, split manifest | [`milestones/M2_dataset/`](../milestones/M2_dataset/README.md) ([report](../milestones/M2_dataset/report.md)) |
| Frozen development fixtures and short/large policy packs (hash-checked) | [`milestones/M4_training/development/`](../milestones/M4_training/development/) |
| Dental and Furniture agent cases | [`src/voice_agent/businesses/`](../src/voice_agent/businesses/) |
| Processed output written here | `data/processed/<business>/` by `python3 scripts/preprocess_m3.py --business solar` (chunks, role views, token report) |
