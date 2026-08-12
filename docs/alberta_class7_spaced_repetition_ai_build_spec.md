# Alberta Class 7 Short-Term Spaced Repetition App

## AI implementation specification

**Specification date:** August 11, 2026  
**Target:** Complete, polished, single-user LAN web app  
**Primary learner:** One person preparing for the Alberta Class 7 knowledge test

## 1. Mission

Implement a compact web application that teaches and tests Alberta Class 7 driving knowledge through short-term spaced retrieval.

The finished application must:

- Run on a trusted home LAN.
- Work well on phones, tablets, and desktop browsers.
- Present multiple-choice questions derived from current official Alberta sources.
- Revisit missed concepts after short delays and expand intervals after correct retrievals.
- Provide 30-question practice exams with a 25 out of 30 pass threshold.
- Persist one learner's progress centrally in SQLite.
- Include a polished visual design.
- Include a verified initial question bank generated from the current official guide.
- Require no human question approval or visual approval during implementation.

Proceed through the entire build using reasonable technical and design judgment. Do not stop to request approval for routine choices.

## 2. Fixed constraints

These decisions are final:

- Single user
- Trusted LAN only
- No authentication
- No cloud services
- No runtime AI calls
- No telemetry or analytics
- No public deployment work
- No learner-facing disclaimer or affiliation banner
- No manual review requirement for the initial question bank
- All initial live questions must have `status: verified`
- The current official guide must be downloaded by the implementation agent
- The app must receive a substantive design pass
- Design decisions are agent-owned and do not require human sign-off
- Question generation and semantic verification must be separate agent passes
- The app must remain small enough to understand and maintain

Keep source provenance in repository data and README documentation. Do not add visible disclaimer text to the learner interface.

## 3. Authoritative sources

### Required official sources

Use the current versions of:

1. Alberta Driver's Guide: Cars and Light Trucks  
   https://open.alberta.ca/publications/drivers-guide
2. Direct current guide PDF resource  
   https://open.alberta.ca/dataset/387f4e8a-6c0a-456a-ab31-995aadaf1f2b/resource/5babee5c-040d-4e41-981a-04f22e839aac/download/tec-drivers-guide-2026.pdf
3. Alberta driver's knowledge test page  
   https://www.alberta.ca/drivers-knowledge-test
4. Alberta Class 7 learner's licence page  
   https://www.alberta.ca/class-7-learners-licence
5. Alberta driver guides overview  
   https://www.alberta.ca/driver-guides-overview-and-pdf-versions

As of this specification, the guide was published in May 2026 and updated June 15, 2026. Verify that the current downloaded resource is still the latest before generating content.

### Source precedence

Use this order when resolving conflicts:

1. Current Driver's Guide for driving rules, signs, and safe-driving content
2. Current Alberta.ca pages for licence and knowledge-test mechanics
3. Current Alberta legislation or regulations for unresolved ambiguity
4. AMA only as an optional external coverage comparison
5. Other practice sites are not authoritative

Do not copy or scrape third-party practice questions.

### Current documented test mechanics

The current official page documents:

- 30 multiple-choice questions
- 25 correct answers required to pass
- One attempt per day
- Payment required for each attempt
- Testing at Alberta registry agent offices

Implement the practice exam using 30 questions and a 25-question pass threshold.

Do not claim or imitate undocumented official topic weighting. Do not implement a countdown timer or an early-failure rule unless a current official Class 7 source explicitly documents it.

## 4. Technical stack

Use:

- Python 3.12
- Flask
- Jinja templates
- Vanilla JavaScript
- Plain CSS
- Python `sqlite3`
- Waitress
- JSON or JSONL for question content
- Pytest

Use a reliable page-preserving PDF extraction method during content generation. Keep PDF-processing dependencies out of the runtime path where practical.

Do not use:

- React
- Vue
- Vite
- A front-end build system
- Docker
- Redis
- An ORM
- Cloud databases
- External authentication
- Runtime LLM APIs
- Analytics SDKs
- A CSS framework that makes the interface look generic

## 5. Required repository structure

Use this structure or a comparably clear alternative:

```text
alberta-learner/
├── app.py
├── schema.sql
├── requirements.txt
├── README.md
├── data/
│   ├── facts.jsonl
│   ├── questions.json
│   └── progress.sqlite3
├── sources/
│   ├── source_manifest.json
│   ├── alberta-drivers-guide-2026.pdf
│   ├── extracted-pages.jsonl
│   └── rendered-pages/
├── reports/
│   ├── content-audit.json
│   └── content-audit.md
├── static/
│   ├── app.css
│   ├── app.js
│   ├── icons/
│   └── signs/
├── templates/
│   ├── base.html
│   ├── dashboard.html
│   ├── study.html
│   ├── exam.html
│   ├── exam_results.html
│   └── settings.html
├── scripts/
│   ├── download_sources.py
│   ├── extract_guide.py
│   ├── validate_content.py
│   ├── build_content_audit.py
│   ├── export_progress.py
│   └── import_progress.py
└── tests/
    ├── test_scheduler.py
    ├── test_queue.py
    ├── test_exam_generation.py
    ├── test_content_validation.py
    ├── test_routes.py
    ├── test_persistence.py
    └── test_export_import.py
```

Do not commit development fixture questions into the live question bank. Keep test fixtures separate.

## 6. Source acquisition and extraction

Implement a repeatable source workflow.

### Download

Create `scripts/download_sources.py` that:

- Resolves or uses the current official guide PDF URL.
- Downloads the PDF into `sources/`.
- Fails clearly on HTTP errors or invalid content type.
- Computes SHA-256.
- Records the source resource URL, direct PDF URL, publication date, update date, download time, hash, and file size in `sources/source_manifest.json`.
- Does not silently replace a changed source without updating the manifest.

### Extract

Create `scripts/extract_guide.py` that:

- Extracts text page by page.
- Preserves PDF page numbers.
- Records printed page numbers when recoverable.
- Normalizes whitespace without destroying the original extracted text.
- Produces `sources/extracted-pages.jsonl`.
- Identifies pages with little text or substantial visual content.
- Renders image-heavy pages that contain signs, diagrams, signals, or road markings into `sources/rendered-pages/`.

Do not rely only on OCR for visual sign content. Inspect rendered pages during question generation and verification.

## 7. Fact ledger

Generate an atomic fact ledger before generating questions.

Each fact must contain:

```json
{
  "fact_id": "stable.topic.fact.identifier",
  "topic": "topic-slug",
  "canonical_statement": "One clear rule or fact in plain language.",
  "source_refs": [
    {
      "pdf_page": 61,
      "printed_page": "55",
      "section": "Section title",
      "exact_excerpt": "Exact supporting text from the source."
    }
  ]
}
```

Requirements:

- One fact per atomic rule.
- Stable IDs.
- Exact evidence excerpts.
- Page and section metadata.
- No unsupported inference presented as a fact.
- Current official web sources may be represented as source records when they define licence or test mechanics not contained in the guide.
- Use legislation only when needed to resolve ambiguity.

Derive the topic taxonomy from the current guide's table of contents. Include all major test-relevant sections.

## 8. Initial question bank

### Target size

Produce an initial live bank containing:

- 90 to 120 distinct verified concepts
- 120 to 180 verified variants
- At least 30 sign, signal, and road-marking concepts
- At least 50 rule or scenario concepts
- Coverage of every major test-relevant guide section
- Multiple variants for commonly confused and safety-critical concepts

A smaller bank is acceptable only when required to avoid ambiguous or unsupported questions. Never pad the bank with weak content to hit a number.

### Required mix

Include:

- Direct rule questions
- Short scenarios
- Right-of-way and intersection scenarios
- Sign recognition
- Traffic signals
- Road markings
- Speed, following, stopping, and parking rules
- Turns, lanes, passing, and merging
- Sharing the road
- Class 7 restrictions and licence rules
- Safe-driving and emergency concepts

### Question requirements

Every live concept must:

- Test one clear concept.
- Reference one or more fact IDs.
- Have at least one variant.
- Have exactly four choices per variant.
- Have exactly one defensible correct answer.
- Include a concise learner-facing explanation.
- Include source page and section references.
- Include exact source excerpts.
- Include a reason each distractor is wrong in the data.
- Have stable IDs.
- Have a successful independent semantic-review record.
- Have `status: verified`.

Do not include:

- `All of the above`
- `None of the above`
- Trick questions
- Double negatives
- Overlapping answer choices
- Unsupported `always` or `never` wording
- Missing-image questions
- Third-party copied questions
- Obsolete historical rules
- Questions with more than one reasonable answer
- Questions that test wording trivia rather than a driving rule

## 9. Content schema

Use a schema equivalent to:

```json
{
  "concept_id": "intersections.uncontrolled.right_of_way.001",
  "topic": "intersections-and-right-of-way",
  "tags": ["right-of-way", "uncontrolled-intersection"],
  "status": "verified",
  "fact_ids": ["intersections.uncontrolled.yield_left_driver"],
  "explanation": "Plain-language explanation.",
  "source_refs": [
    {
      "guide_edition": "2026-06-15",
      "pdf_page": 61,
      "printed_page": "55",
      "section": "Uncontrolled intersections",
      "exact_excerpt": "Exact supporting source excerpt."
    }
  ],
  "verification": {
    "method": "independent_agent_review_plus_deterministic_checks",
    "reviewed_at": "2026-08-11T00:00:00Z",
    "review_batch": "initial-bank-v1",
    "checks": [
      "source_excerpt_match",
      "single_correct_answer",
      "distractor_review",
      "semantic_source_review"
    ]
  },
  "variants": [
    {
      "variant_id": "scenario-a",
      "prompt": "Question text.",
      "image": null,
      "choices": [
        {
          "id": "a",
          "text": "Choice text",
          "why_wrong": null
        },
        {
          "id": "b",
          "text": "Choice text",
          "why_wrong": "Why this is wrong."
        },
        {
          "id": "c",
          "text": "Choice text",
          "why_wrong": "Why this is wrong."
        },
        {
          "id": "d",
          "text": "Choice text",
          "why_wrong": "Why this is wrong."
        }
      ],
      "correct_choice_id": "a"
    }
  ]
}
```

Shuffle choices at presentation time. Record the exact displayed order with every attempt.

## 10. Automated question verification

### Verification model

Static tests cannot independently prove semantic correctness. Use both:

1. Deterministic source and structure validation
2. A separate semantic verifier agent operating in a fresh context from the generator

Do not mark a question `verified` based only on schema validation.

### Generation pass

The generator pass should:

- Work from the fact ledger, not general memory.
- Generate questions in bounded batches.
- Provide exact fact and source references.
- Write distractor rationales.
- Avoid marking output verified.

### Independent verifier pass

The verifier pass should receive only the material required to judge each item:

- Prompt
- Choices
- Declared correct choice
- Explanation
- Fact records
- Exact source excerpts
- Source page image when relevant

The verifier must evaluate:

- Is the prompt supported by the source?
- Is the declared answer correct under the exact scenario?
- Is exactly one answer defensible?
- Are all distractors wrong for a clear reason?
- Is necessary context present?
- Is wording clear and nontricky?
- Is the rule current?
- Does any image accurately represent the question?

Reject uncertain items instead of repairing them silently. Repaired items must be re-reviewed.

Only after the verifier passes the item and deterministic checks pass may the final build write `status: verified`.

### Deterministic validator

Create `scripts/validate_content.py`. It must reject:

- Duplicate concept IDs
- Duplicate variant IDs
- Duplicate choice IDs
- Fewer or more than four choices
- Missing or invalid correct-choice ID
- Multiple declared correct choices
- Missing topic, explanation, fact ID, source page, section, or excerpt
- Evidence excerpt absent from the normalized cited page
- Missing fact records
- Missing image assets
- Unknown status or topic
- Any active item not marked `verified`
- Missing independent-review metadata
- Failed semantic-review verdict
- Duplicate or near-duplicate prompts above a documented threshold
- Duplicate normalized choice text
- Banned answer patterns
- Fewer than 30 distinct verified concepts
- Missing required topic coverage

Produce:

- `reports/content-audit.json`
- `reports/content-audit.md`

The report must summarize:

- Source manifest and hash
- Total facts
- Total concepts and variants
- Counts by topic and question type
- Visual-question count
- Verification-pass count
- Rejected-item count and reasons
- Duplicate and ambiguity checks
- Coverage gaps

No human approval step is required after the report passes.

## 11. Scheduler

Implement a deterministic short-term scheduler.

### Stored concept state

```text
stage
due_at
lapses
correct_streak
times_seen
times_correct_first_try
last_seen_at
last_variant_id
minimum_attempt_index
```

### Intervals

```python
INTERVALS = [
    timedelta(minutes=30),
    timedelta(hours=4),
    timedelta(days=1),
    timedelta(days=3),
    timedelta(days=7),
]
```

### Correct answer

- Increase stage by 1, capped at final stage.
- Schedule using the corresponding interval.
- Increment correct streak.
- Increment first-attempt success count.

### Wrong answer

- Set `due_at` to 5 minutes from now.
- Set `minimum_attempt_index` to current global attempt sequence plus 5.
- Move stage back by 2, minimum 0.
- Reset correct streak.
- Increment lapse count.

A missed concept is eligible only when both the due time and minimum attempt index conditions are satisfied.

### Queue priority

1. Overdue concepts with lapses
2. Other overdue concepts
3. Unseen concepts
4. Early reviews only through an explicit extra-practice action

Within the same priority:

- Prefer more lapses.
- Randomize close ties.
- Avoid adjacent variants of the same concept.
- Avoid more than two consecutive questions from one narrow topic.
- Avoid immediately repeating the previous variant.

### Optional test date

When a normal interval crosses the configured test time, schedule one final review before the test.

Use a simple bounded rule:

```python
normal_due = now + interval

if test_at and normal_due >= test_at:
    remaining = test_at - now
    review_buffer = clamp(remaining * 0.20, minutes=30, hours=12)
    due_at = max(now + timedelta(minutes=5), test_at - review_buffer)
else:
    due_at = normal_due
```

Never schedule a review after the configured test time due to compression logic.

Use an injected or frozen clock for tests. Never use sleeps.

## 12. Study mode

Default session size: 20 first presentations.

Required behaviour:

- Select due and unseen concepts using scheduler priority.
- Present one question per screen.
- Permit one answer per presentation.
- Lock choices after selection.
- Record first answer, response time, and displayed choice order.
- Clearly display correct or incorrect state.
- Show the correct choice.
- Show explanation and local source page link.
- Require an explicit Next action.
- Reinsert missed concepts only after both spacing conditions pass.
- End cleanly after the session target and eligible retries are exhausted.
- Show concepts due later.
- Offer another session or weak-item continuation.

Keyboard controls:

- `1` to `4` answer
- `Enter` advances after feedback
- `Esc` closes optional overlays

Prevent duplicate submissions caused by double-click, refresh, or back navigation.

## 13. Practice exam mode

Required behaviour:

- Exactly 30 questions
- 30 unique concept IDs
- Shuffled question and answer order
- Balanced internal topic sampling
- No correctness feedback before submission
- Clear unanswered-question tracking
- Submission confirmation
- 25 out of 30 displayed as a pass
- Complete results review
- Topic breakdown
- Source links for missed questions
- Stored exam history

Scheduler integration:

- Do not update progress until a completed exam is submitted.
- On submission, apply correct and wrong scheduler transitions exactly once.
- Abandoned exams must not change concept progress.
- Exam submission must be idempotent.

Do not implement an official-looking countdown timer. An elapsed-time display is optional.

## 14. Dashboard and settings

### Dashboard

Include:

- Due now
- Unseen concepts
- First-attempt accuracy
- Weak topics
- Recent practice-exam scores
- Optional test-date countdown
- Primary Study action
- Primary Practice Exam action

A readiness indicator may use:

- Three recent scores of at least 27 out of 30
- At least 80% first-attempt accuracy in each major topic
- Fewer than 10 overdue concepts

Do not block use based on readiness.

### Settings

Include:

- Optional test date and time
- Default session length
- Export progress
- Import progress
- Reset progress with explicit confirmation

Store timestamps in UTC. Display in `America/Edmonton`.

## 15. Visual design requirements

Design is part of completion.

### Direction

Create a coherent, modern visual system that feels focused and reassuring rather than childish or institutional.

Use subtle inspiration from roads, signs, navigation, or Alberta landscapes without reproducing government branding.

Required qualities:

- Clear hierarchy
- Generous spacing
- Strong typography
- Large phone-friendly answer cards
- Distinct study, feedback, exam, and result states
- Correct and incorrect communication through text, iconography, and colour together
- Restrained motion
- Purposeful dashboard visuals
- Good empty, loading, error, and completion states
- Local assets and system fonts so offline use remains complete

Do not ship a raw form layout, a generic admin dashboard, or an unmodified CSS framework appearance.

### Accessibility and interaction

- Visible keyboard focus
- Comfortable touch targets
- No colour-only feedback
- Semantic labels
- Reduced-motion support
- Readable contrast
- Question images with meaningful alternative text
- Keyboard-operable core flow

### Agent-owned visual review

Render and inspect at:

- 390 x 844
- 768 x 1024
- 1440 x 900

At every viewport verify:

- No horizontal scroll
- No clipped content
- No overlapping controls
- Readable text
- Properly scaled question images
- Visible primary actions
- Usable keyboard focus
- Good feedback states

Save representative screenshots under a development artifact directory. Correct visual issues without requesting human approval.

## 16. Database

Implement at minimum:

```sql
CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE concept_progress (
    concept_id TEXT PRIMARY KEY,
    stage INTEGER NOT NULL DEFAULT 0,
    due_at TEXT,
    lapses INTEGER NOT NULL DEFAULT 0,
    correct_streak INTEGER NOT NULL DEFAULT 0,
    times_seen INTEGER NOT NULL DEFAULT 0,
    times_correct_first_try INTEGER NOT NULL DEFAULT 0,
    last_seen_at TEXT,
    last_variant_id TEXT,
    minimum_attempt_index INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mode TEXT NOT NULL CHECK (mode IN ('study', 'exam')),
    started_at TEXT NOT NULL,
    ended_at TEXT,
    score INTEGER,
    total INTEGER,
    submitted INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_sequence INTEGER NOT NULL UNIQUE,
    session_id INTEGER NOT NULL,
    concept_id TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('study', 'exam')),
    shown_at TEXT NOT NULL,
    answered_at TEXT NOT NULL,
    selected_choice_id TEXT NOT NULL,
    correct INTEGER NOT NULL CHECK (correct IN (0, 1)),
    displayed_choice_order TEXT NOT NULL,
    response_ms INTEGER,
    FOREIGN KEY(session_id) REFERENCES sessions(id)
);

CREATE TABLE exam_items (
    session_id INTEGER NOT NULL,
    position INTEGER NOT NULL,
    concept_id TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    displayed_choice_order TEXT NOT NULL,
    selected_choice_id TEXT,
    PRIMARY KEY(session_id, position),
    FOREIGN KEY(session_id) REFERENCES sessions(id)
);
```

Use transactions for answer and exam submission. Enforce idempotency.

## 17. Routes or equivalent application actions

A reasonable route design is:

```text
GET  /
GET  /study
POST /study/start
POST /study/answer
POST /study/next
GET  /exam
POST /exam/start
POST /exam/answer
POST /exam/submit
GET  /exam/<session_id>/results
GET  /settings
POST /settings
GET  /source/guide.pdf
GET  /export
POST /import
POST /reset
```

Use POST-redirect-GET or another safe pattern to prevent accidental duplicate writes.

Do not expose correct answers through client-side data before an exam is submitted. Server-render or serve only the fields needed for the current unanswered exam item.

## 18. Required tests

### Scheduler

- New correct answer schedules 30 minutes.
- New wrong answer schedules 5 minutes.
- A missed item requires 5 intervening attempts.
- Time and intervening-attempt conditions are both enforced.
- Wrong at later stage moves back 2 stages.
- Stage bounds are respected.
- Test-date compression never schedules after the test.
- Lapsed overdue concepts outrank unseen concepts.
- Topic and concept anti-repetition rules work.

### Question content

- Every live item is `verified`.
- Every live item has a passed independent review record.
- Every excerpt exists on the cited extracted page.
- Every fact reference resolves.
- Every visual asset exists.
- Exactly four unique choices exist.
- Exactly one valid correct-choice ID exists.
- IDs are globally valid and unique where required.
- Banned answer patterns are absent.
- Near-duplicate questions are detected.
- Topic coverage thresholds pass.
- At least 30 distinct concepts are available.

### Study flow

- First answer is stored once.
- Choice order is stored.
- Double submission is harmless.
- Correctness is shown only after study submission.
- Missed concepts re-enter only when eligible.
- Session completion is deterministic.

### Practice exam

- Exactly 30 unique concepts.
- Correct answer mapping survives choice shuffling.
- Insufficient bank fails clearly.
- Correctness cannot be obtained before submission.
- Abandoned exams do not update progress.
- Submitted exams update all items once.
- Duplicate submission does not update twice.
- 25 out of 30 displays a pass.

### Persistence and backup

- Restart preserves progress.
- Export and import round-trip.
- Malformed import cannot corrupt state.
- Reset clears learner state but not content.

### Interface

- Core routes succeed.
- Labels and keyboard controls exist.
- Required viewports do not exhibit obvious overflow.
- Source PDF page links resolve locally.

## 19. README requirements

Document exact commands for:

- Creating a virtual environment
- Installing dependencies
- Downloading and extracting sources
- Generating or rebuilding the fact ledger and question bank
- Running independent verification
- Running deterministic content validation
- Running tests
- Initializing the database
- Starting Waitress on `0.0.0.0:8080`
- Finding the host LAN address
- Local firewall configuration
- Exporting and importing progress
- Rebuilding content when the official guide changes

Do not instruct public port forwarding.

## 20. Implementation order

Complete work in this order unless a dependency requires a small adjustment:

1. Scaffold project and database.
2. Implement source download and manifest.
3. Extract page-preserving text and visual pages.
4. Derive topic taxonomy and fact ledger.
5. Generate question batches.
6. Run separate semantic verifier batches.
7. Build final verified live bank.
8. Implement deterministic validator and audit report.
9. Implement scheduler and queue.
10. Implement study flow.
11. Implement practice exams and results.
12. Implement dashboard, settings, export, and import.
13. Complete the visual design pass.
14. Render and inspect required viewports.
15. Run the full test suite and content audit.
16. Launch on the LAN and verify access from another device when the environment permits.

Do not pause for design or question approvals. Reject uncertain content, make bounded corrections, and continue.

## 21. Completion criteria

The implementation is complete only when all of the following are true:

- The app starts through Waitress and binds to `0.0.0.0:8080`.
- Another LAN device can open it when networking permits.
- No internet connection is needed after setup.
- The current official guide has been downloaded, hashed, and extracted.
- The bank contains at least 90 distinct verified concepts.
- At least 30 verified concepts cover signs, signals, or road markings.
- Every live item passed independent semantic review and deterministic validation.
- The complete content audit passes.
- The complete test suite passes.
- Study scheduling matches this specification.
- Practice exams contain 30 unique concepts and score 25 as a pass.
- Progress persists and export/import works.
- The UI has been visually inspected at phone, tablet, and desktop sizes.
- The interface looks finished rather than provisional.
- No human approval was required to reach this state.

## 22. Out of scope

Do not implement in the initial build:

- Multiple learners
- Authentication
- Public hosting
- Cloud sync
- Native apps
- Social features
- Leaderboards
- Runtime question generation
- Full question-editor or approval UI
- Third-party question scraping
- Anki import or export
- FSRS or SM-2
- Undocumented official weighting
- Countdown timer
- Complex gamification
- Push notifications

Preserve stable IDs and source metadata so a full review and editing tool can be added later.

## 23. Research basis

The learning design is based on retrieval practice, feedback, spacing, and successive relearning. The exact intervals are a simple product heuristic for short-term permit-test study, not a claim that one precise interval sequence is scientifically universal.

Useful research references:

- https://journals.sagepub.com/doi/abs/10.1177/09637214221100484
- https://pubmed.ncbi.nlm.nih.gov/21707204/
- https://pubmed.ncbi.nlm.nih.gov/20951630/
- https://pubmed.ncbi.nlm.nih.gov/24059563/
- https://journals.sagepub.com/doi/abs/10.3102/0034654316689306
