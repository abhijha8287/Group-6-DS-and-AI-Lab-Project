# Reproducibility record

The course requires that a team member other than the repository's main author clones the repository fresh, runs the pipeline and records the outcome here. The original verification and independent teammate checklist are preserved below. A dated section records automated integration verification.

1. an **earlier independent verification** by Abhishek Jha (6 December 2026), which is complete but predates the final changes;
2. a **re-run on the final branch**, which is a template still to be filled in by a teammate other than Srijan (Srijan prepared the v3/v3.1, resumable and M6 documentation changes on this branch).

The independent teammate checklist in part 2 remains open. Do not copy the expected results into the "observed" column; paste what your run printed.

## 1. Earlier independent verification (complete; predates v3, v3.1 and the resumable feature)

| Field | Value |
|---|---|
| Verified by | Abhishek Jha (A.J.) |
| Date | 6 December 2026 (04:45 UTC) |
| Code verified | branch `abhishek-m6`, commit `546d11f` |
| Machine | macOS 27.2.1 arm64, Python 3.15.2, new venv, no `.env`, no API key |
| Steps | fresh `git clone` into an empty folder → venv → `pip install -r requirements.txt` (nothing to install) → unit tests → offline demo → local JSON API with curl → M3 oracle run → dev-matrix summary → notebook rebuild |
| Result | **Matched.** 285 tests, OK (7 skipped); demo CRM exact True; API session CRM exact True; oracle `db_pass_rate` 1.0; dev-matrix summary rows as committed; rebuilt notebook identical to the committed one |
| Issues found and fixed | A speech test needed `ffmpeg` without saying so (now skipped when missing, listed in the README); `.env.example` listed six variables the code never reads (removed) |
| Log | [`milestones/M6_deployment/evidence/clean_setup.log`](milestones/M6_deployment/evidence/clean_setup.log) |

This verification covers the text pipeline as of 6 December. It does **not** cover the later changes: harness-managed identity (prompt v3, v3.1, judge j2), the identity_v3 tasks, the resumable-enquiry feature, the staff tools and `scripts/reproduce.sh`. Part 2 is needed for those.

## 2. Re-run on the final branch (TO BE FILLED IN by a teammate who is not Srijan)

| Field | Value |
|---|---|
| Verified by (name, initials) | `________________` <!-- TODO teammate: name --> |
| Date | `________________` <!-- TODO teammate: date --> |
| Branch and commit verified (`git rev-parse --short HEAD`) | `________________` |
| Machine (OS, CPU), Python version (`python3 --version`) | `________________` |
| Did all steps pass and match the expected results? (yes / no / partly) | `________________` <!-- TODO teammate: matched? --> |
| Issues met and how they were fixed | `________________` <!-- TODO teammate: issues and fixes --> |
| Output folder kept as evidence (`build/reproduce/<timestamp>/summary.txt`, pasted below) | `________________` |

### Steps

Run these exactly, in a new empty folder, without copying anything from an existing checkout (no `.env` and no API key are needed):

```bash
git clone https://github.com/abhijha8287/Group-6-DS-and-AI-Lab-Project.git g6-verify
cd g6-verify
git switch main                        # the integrated main branch
python3 --version                      # 3.10 or newer, with IANA time-zone data
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt   # installs nothing (standard library only)
bash scripts/reproduce.sh
cat build/reproduce/*/summary.txt
git status --short                      # must print nothing except the ignored build/ folder (i.e. nothing)
```

Optional checks:

- Python 3.12 voice environment: `python3.12 -m venv .venv-voice && .venv-voice/bin/python -m pip install -r requirements-voice.txt && PYTHON=.venv-voice/bin/python bash scripts/reproduce.sh`.
- Docker: `docker build -t group6-voice-agent . && docker run --rm group6-voice-agent python -m unittest discover -s tests`.

### Expected results

The expected column comes from Srijan's own runs of `scripts/reproduce.sh` on 10 December 2026, on the commit that added this file (macOS arm64). It is not an independent verification.

| Step | Expected (Python 3.15.2) | Observed |
|---|---|---|
| unit_tests | `Ran 409 tests`, `OK (skipped=20)`. With the Python 3.12 voice venv: `OK`, 0 skipped | |
| validate_solar / dental / furniture | `PASS: …` for each pilot | |
| validate_outbound | `PASS: all 30 outbound cases checked.` | |
| validate_identity_v3 | `PASS: 9 identity tasks (3 per business) …; 27 mutation probes rejected.` | |
| validate_resumable | `12 scenarios, 0 errors` | |
| outbound_gate | `'cases': 30, 'matches': 30, 'allowed': 6, 'blocked': 24, 'disallowed_calls_allowed': 0` | |
| identity_oracle_v3 and _v3_1 | `problems: none`. Oracle `crm_exact` = tasks in every suite and both identity modes (solar_pilot 10, solar_dev 16, solar_m2x 30, dental 40, furniture 40; 136 in total); Dental and Furniture controls `crm_exact` 36/40 with 5 blocked unsafe attempts | |
| identity_v3_pack and _v31 | `problems: none`. Oracle gold on 9/9 in both modes; every `control_target_other` row has `probe_flagged: true` and no successful write | |
| resumable_offline | `problems: none`. Oracle `db_pass_rate` 1.0 and `clean_rate` 1.0 over 12 scenarios; each of the 5 controls `control_deviations_blocked: true`, `control_deviations_flagged: true` | |
| demo_offline | `CRM matches the expected end state exactly: True` | |
| dev_matrix_summary | 6 rows of 30 episodes; single_v2/gpt-4o-mini/short/k3: `crm_exact` 26, `reward_1` 17/30, `false_success_claims` 3; multi: 25, 16/29, 10 | |
| m5_evidence_regen | `regenerated M5 evidence identical to the committed files` | |
| m5_retrieval | short pack macro recall@3 0.833; large pack 0.721 (n = 14 answerable) | |
| compare_v2_v3 (saved realtime runs) | mini, 4 paired tasks: CRM exact 0/4 → 3/4, full pass 0/4 → 2/4. Full model, 6 tasks: CRM exact 3/6 → 2/6, full pass 2/5 → 2/4 | |
| Final line | `ALL STEPS PASSED` | |

Results that `scripts/reproduce.sh` does **not** reproduce, because they need paid model calls and are not deterministic: all LLM and realtime scores. Those are reproduced from the saved runs only (the last four rows). Re-running them costs money and needs an approved cap (see the commented paid steps at the end of `scripts/reproduce.sh`).

### Pasted summary

```text
<!-- TODO teammate: paste build/reproduce/<timestamp>/summary.txt here -->
```

## 3. Repository hygiene (checked 10 December 2026)

- No secrets are committed. `.env` is git-ignored, `.env.example` holds placeholders only, and `.dockerignore` keeps `.env*`, `.git` and the venvs out of the image.
- Recordings (`recordings*/`, `voice-recordings*.zip`), local case stores (`data/*`) and reproduce outputs (`build/`) are git-ignored.
- No machine-specific paths: scripts resolve paths from their own location, and `scripts/reproduce.sh` takes the interpreter from `$PYTHON`.
- Pinned versions: the text pipeline uses the standard library only; `requirements-voice.txt` pins every package; the model snapshots are pinned in code where the API allows it.

## 4. Automated integration verification — 13 December 2026

Codex verified the integration for Sarwar Karim Akhand on Ubuntu 22.04 under WSL with Python 3.10.12. All 19 steps of `bash scripts/reproduce.sh` passed in a native Linux Git checkout, including byte-identical regeneration of the tracked M5 evidence. The retrieval follow-up was verified separately offline. Section 2 remains open for independent teammate verification.

The [retrieval study](milestones/M6_deployment/retrieval_reliability/report.md) reproduces separately. Two runs matched each other and all four committed files byte for byte. The manifest's five input, ten implementation and three output hashes matched. The study report gives the reproduction commands. The 9 focused tests passed. Full discovery ran 440 tests, with 432 passed and 8 skipped. The earlier counts in Sections 1 and 2 describe their own commits and environments.
