# Alberta Learner

Alberta Learner is a small, single-user Flask app for preparing for Alberta's Class 7 knowledge test. It runs on a trusted home LAN, stores progress centrally in SQLite, and needs no internet connection at runtime.

The live content was built from the current Government of Alberta Driver's Guide: Cars and Light Trucks. The source workflow records the PDF URL, edition dates, download timestamp, SHA-256, extracted page count, and rendered visual pages in `sources/source_manifest.json`.

## Current source record

- Guide resource: <https://open.alberta.ca/publications/drivers-guide>
- Direct PDF: <https://open.alberta.ca/dataset/387f4e8a-6c0a-456a-ab31-995aadaf1f2b/resource/5babee5c-040d-4e41-981a-04f22e839aac/download/tec-drivers-guide-2026.pdf>
- Edition: May 2026, updated June 15, 2026
- Downloaded: recorded exactly in `sources/source_manifest.json`
- SHA-256: `44674c9522de5fc61adb3a37a45b9cad549ebb941dd526b275b226fbc4b4d7d9`
- PDF pages: 126; visual pages rendered: 38
- Test mechanics checked against [Alberta's driver's knowledge test page](https://www.alberta.ca/drivers-knowledge-test) and [Class 7 learner's licence page](https://www.alberta.ca/class-7-learners-licence): 30 multiple-choice questions, 25/30 to pass, one attempt per day, paid attempts, at registry agent offices.

The app does not claim to reproduce undocumented official topic weighting, question selection, timing, or early-failure behaviour.

## Run locally

Python 3.12 is required.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -c 'from storage import init_db; init_db()'
.venv/bin/waitress-serve --listen=0.0.0.0:8080 app:app
```

Open <http://127.0.0.1:8080>. Waitress binds to `0.0.0.0:8080`, so another device on the trusted LAN can use `http://HOST-LAN-IP:8080` when local firewall rules permit it.

Find the host address with one of:

```bash
hostname -I
ip addr
```

If needed, allow inbound TCP port 8080 only on the private/home network profile using the host operating system's firewall. Do not port-forward this service or expose it to the public internet.

## Source and content rebuild

The source workflow is intentionally repeatable and fails closed when an existing PDF changes unexpectedly.

```bash
.venv/bin/python scripts/download_sources.py
.venv/bin/python scripts/extract_guide.py
.venv/bin/python scripts/generate_content.py
.venv/bin/python scripts/independent_review.py
.venv/bin/python scripts/build_content_audit.py
```

`download_sources.py` refuses to silently replace a different existing PDF. After reviewing an official source change, use `--replace`, then regenerate and re-review the content:

```bash
.venv/bin/python scripts/download_sources.py --replace
.venv/bin/python scripts/extract_guide.py
.venv/bin/python scripts/generate_content.py
.venv/bin/python scripts/independent_review.py
.venv/bin/python scripts/build_content_audit.py
```

The generator writes candidates to `data/questions-draft.json`. The separate review pass writes only passed items to `data/questions.json` with `status: verified`. Facts are stored in `data/facts.jsonl`; page-preserving extraction is in `sources/extracted-pages.jsonl`. The audit is written to `reports/content-audit.json` and `reports/content-audit.md`.

The initial bank contains 118 verified concepts, 122 verified variants, 40 sign/signal/road-marking concepts, and 78 rule/scenario concepts. All 10 major guide sections are represented.

## Tests and checks

```bash
.venv/bin/python scripts/build_content_audit.py
.venv/bin/pytest -q
```

The test suite covers interval scheduling, minimum intervening attempts, date compression, queue priority, content provenance, exam generation and privacy, idempotent study/exam writes, persistence, reset, export/import, core routes, and the local source PDF.

## Progress backup

Use the web app's Settings page or the command-line wrappers:

```bash
.venv/bin/python scripts/export_progress.py /path/to/ablearners-progress.json
.venv/bin/python scripts/import_progress.py /path/to/ablearners-progress.json
```

Imports are schema-checked and transactional. Reset from Settings requires typing `RESET`; it clears learner state and exam history while keeping content and settings.

## Design and interaction

The interface uses local CSS, system fonts, accessible labels, visible focus, large touch-friendly answer cards, text plus icon plus colour feedback, reduced-motion support, and keyboard controls:

- `1`–`4`: choose an answer
- `Enter`: advance after study feedback
- `Esc`: dismiss flash messages

Representative viewport artifacts are saved under `artifacts/screenshots/` during development. The required review sizes are 390×844, 768×1024, and 1440×900.

## Scope

This first version deliberately excludes accounts, authentication, cloud sync, analytics, runtime AI, third-party question scraping, public hosting, countdown timers, undocumented government test weighting, and multi-learner features.
