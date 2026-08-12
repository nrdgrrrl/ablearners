# Alberta Class 7 Short-Term Spaced Repetition App

## Approved project plan

**Date:** August 11, 2026  
**Status:** Approved for implementation  
**Primary user:** One learner studying for the Alberta Class 7 knowledge test  
**Deployment:** Private home LAN

## 1. Project goal

Build a polished, single-user web app that helps one learner prepare for Alberta's Class 7 knowledge test through repeated multiple-choice retrieval practice.

The app should be useful within days or weeks, not optimized for knowledge retention over months or years. It should run on a computer on the home LAN and be usable from a phone, tablet, or laptop without accounts, cloud hosting, or external services at runtime.

The core learning loop is:

1. Present one multiple-choice question.
2. Record the learner's first answer.
3. Immediately show the correct answer and a clear explanation.
4. Place a missed concept behind several other questions.
5. Reintroduce it after a short delay.
6. Increase the delay after repeated correct retrievals.
7. Use practice exams to measure readiness under test-like conditions.

This is a short-horizon mastery trainer, not an Anki clone.

## 2. Fixed project decisions

These decisions are approved and should not be reopened during the initial implementation:

- The app is single-user and runs only on a trusted LAN.
- No login, account system, cloud synchronization, telemetry, advertising, or public deployment is required.
- No learner-facing disclaimer or affiliation banner is required.
- Source provenance should still be retained in repository metadata and question records.
- The coding agent will download the current official Alberta guide during implementation.
- There will be no manual question-by-question approval before launch.
- The coding agent is responsible for generating and verifying the initial question bank.
- Every question included in the initial live bank must be marked `verified`.
- Automated source checks and a separate agent review pass will replace a human verification pass.
- Victoria may spot-check questions during use, but launch must not depend on that.
- The app must look intentionally designed. A raw developer interface or default Bootstrap-style admin panel is not acceptable.
- The coding agent should make and validate design decisions without stopping for human approval.
- The first useful version should remain small enough to complete in one focused build session.

## 3. Current Alberta source findings

### Official study source

The current authoritative study source is the **Alberta Driver's Guide: Cars and Light Trucks**, published in May 2026 and updated June 15, 2026. The Alberta Class 7 page directs learners to study the Driver's Guide before taking the knowledge test.

The coding agent will download the current PDF from the official Alberta Open Government resource page and record:

- Resource URL
- Direct PDF URL
- Publication and update dates
- Download timestamp
- SHA-256 hash
- Extracted page count
- Extraction tool and version

### Current official test mechanics

The current Alberta knowledge test page states that the test:

| Property | Current official requirement |
|---|---:|
| Format | Multiple choice |
| Questions | 30 |
| Passing score | 25 out of 30 |
| Retakes | Once per day |
| Cost | Payment is required for every attempt |
| Location | Alberta registry agent office |

The current official page does not publish a current question bank, topic weighting, countdown duration, or enough detail to reproduce the government's exact test-selection algorithm.

The app should therefore simulate only the mechanics that are currently documented:

- 30 questions
- Multiple choice
- 25 correct to pass
- No feedback until a practice exam is submitted

The app should not invent an official topic distribution, countdown timer, or early-termination rule.

### Official sample questions

No current Government of Alberta sample test or published Class 7 question bank was located in the current official pages.

An archived 2006 government document refers to an older official practice test, but it also describes an obsolete 20-question test with 17 required to pass. It must not be used as a current source.

AMA currently provides an Alberta Class 7 practice exam. It may be used later as an external coverage spot-check, but its questions should not be scraped, copied, or treated as government-authoritative content.

### Source hierarchy

When sources differ, use this order:

1. Current Alberta Driver's Guide for driving rules, signs, and safe-driving content.
2. Current Alberta.ca licensing and knowledge-test pages for test and licence mechanics.
3. Current Alberta legislation or regulations when the guide is unclear or a rule needs confirmation.
4. AMA only as an external comparison or coverage check.
5. Other study sites only as possible inspiration for topics, never as factual authority.

## 4. Learning design

### Why this approach

Retrieval practice generally produces stronger learning than passive rereading. Feedback improves the value of testing, and repeated correct retrieval across spaced sessions is a well-supported approach often described as successive relearning.

Multiple-choice practice is appropriate because the real Alberta test is multiple choice. It also matches the learner's preferred way of studying. The design must still avoid teaching the location or visual shape of the answer instead of the underlying rule.

### One answer per presentation

The learner gets one answer attempt each time a question appears.

After selecting an answer:

- Lock all choices.
- Record the first answer and exact displayed option order.
- Clearly show whether it was correct.
- Identify the correct answer.
- Show a concise explanation.
- Show the source section and local PDF page link.
- Require an explicit **Next** action.

Do not let the learner click choices repeatedly until the correct option lights up. That measures elimination and screen familiarity, not first-attempt recall.

### Concept-based scheduling

Scheduling operates on a `concept_id`, not on individual wording.

One concept may have several variants. For example, a right-of-way rule can appear as:

- A direct rule question
- A short scenario
- A diagram-based question
- A reversed perspective question

Variants reduce memorization of wording while preserving progress for the underlying concept.

## 5. Short-term repetition algorithm

Use a deterministic scheduler. Do not implement SM-2, FSRS, machine learning, or an Anki-compatible model.

### Concept state

Each concept stores:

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

### Review intervals

| Result | Next eligible review |
|---|---:|
| New concept answered incorrectly | 5 minutes, after at least 5 other concept attempts |
| First correct retrieval | 30 minutes |
| Second correct retrieval | 4 hours |
| Third correct retrieval | 1 day |
| Fourth correct retrieval | 3 days |
| Fifth and later correct retrievals | 7 days |
| Incorrect at a later stage | 5 minutes, move back 2 stages |

A missed concept becomes eligible only after both conditions are true:

- At least 5 minutes have passed.
- At least 5 other concept attempts have occurred.

If the session ends first, the concept remains due for the next session.

### Scheduler pseudocode

```python
INTERVALS = [
    timedelta(minutes=30),
    timedelta(hours=4),
    timedelta(days=1),
    timedelta(days=3),
    timedelta(days=7),
]


def record_answer(progress, correct, now, global_attempt_count):
    if correct:
        progress.stage = min(progress.stage + 1, len(INTERVALS))
        progress.due_at = now + INTERVALS[progress.stage - 1]
        progress.correct_streak += 1
    else:
        progress.stage = max(0, progress.stage - 2)
        progress.due_at = now + timedelta(minutes=5)
        progress.minimum_attempt_index = global_attempt_count + 5
        progress.correct_streak = 0
        progress.lapses += 1
```

### Test-date compression

Store an optional test date and time.

When the normal interval would place a review after the test, cap it to one useful review before the test. Do not compress every item into the final hour.

A simple implementation is acceptable:

```python
normal_due = now + interval

if test_at and normal_due >= test_at:
    remaining = test_at - now
    review_buffer = clamp(remaining * 0.20, minutes=30, hours=12)
    due_at = max(now + timedelta(minutes=5), test_at - review_buffer)
else:
    due_at = normal_due
```

If the test is too close for a useful future interval, leave the item due now rather than scheduling it after the test.

### Queue priority

Select the next concept in this order:

1. Overdue concepts with previous lapses
2. Other overdue concepts
3. Unseen concepts
4. Early reviews only through an explicit extra-practice action

Within a priority tier:

- Prefer concepts with more lapses.
- Randomize among similarly weak concepts.
- Avoid adjacent variants of the same concept.
- Avoid more than two questions from the same narrow topic in a row.
- Avoid reusing the immediately previous variant when another exists.

## 6. Study sessions

The default session should contain approximately 20 first presentations.

A study session should:

- Mix overdue and unseen concepts.
- Reinsert eligible missed concepts after spacing conditions are met.
- Display progress without pressuring the learner to rush.
- End cleanly rather than creating an infinite feed.
- Show concepts due later after completion.
- Offer a clear **Continue weak items** or **Start another session** action.

Recommended keyboard controls:

- `1` to `4` select an answer
- `Enter` advances after feedback
- `Esc` closes nonessential overlays

## 7. Practice exam mode

Practice exams should:

- Contain exactly 30 questions.
- Use 30 unique `concept_id` values.
- Shuffle question selection and answer order.
- Use a balanced internal topic sampler without claiming official weighting.
- Give no correctness feedback until submission.
- Display 25 out of 30 as a pass.
- Show total score and topic breakdown afterward.
- Show every missed question with its explanation and source.
- Update the scheduler only after the exam is submitted.
- Treat correct exam answers as successful retrievals.
- Treat wrong exam answers as lapses and schedule them for study.
- Make no scheduler changes for an abandoned exam.
- Store exam history.

Do not add a countdown timer. An unobtrusive elapsed-time display is acceptable but not required.

### Readiness indicator

The app may show an internal readiness indicator based on:

- At least 27 out of 30 on three recent practice exams
- At least 80% first-attempt accuracy in each major topic
- Fewer than 10 overdue concepts

This is an app heuristic, not a requirement to unlock anything.

## 8. Question-bank strategy

### Initial bank target

Aim for an initial live bank of:

- 90 to 120 distinct verified concepts
- 120 to 180 verified question variants
- Coverage of every major test-relevant section in the current guide
- At least 30 sign, signal, and road-marking concepts
- At least 50 rule or driving-scenario concepts
- Multiple variants for commonly confused or safety-critical concepts

Coverage and confidence matter more than hitting an exact count. Omit genuinely ambiguous items rather than forcing them into the bank.

### Required question types

The initial bank should include a useful mix of:

- Direct rule questions
- Short driving scenarios
- Right-of-way and intersection scenarios
- Sign recognition
- Traffic signal interpretation
- Road-marking interpretation
- Speed, distance, parking, and stopping rules
- Lane use, turns, passing, and merging
- Sharing the road
- Class 7 restrictions and licensing rules
- Safe-driving and emergency-response concepts

The final topic taxonomy should be derived from the current guide's table of contents rather than invented in advance.

### Question-writing rules

Every live question must:

- Test one clear concept.
- Have exactly four answer choices.
- Have exactly one defensible correct answer.
- Use plain language.
- Include a concise explanation.
- Include an explanation for why each distractor is wrong in source data, even if the UI initially shows only the main explanation.
- Cite one or more exact source excerpts and page numbers.
- Use stable concept, variant, and choice IDs.
- Be marked `verified`.

Avoid:

- `All of the above`
- `None of the above`
- Trick questions
- Double negatives
- Unsupported absolutes such as `always` or `never`
- Answer choices that overlap
- Questions whose answer depends on an image that is not displayed
- Tiny wording differences that the source does not support
- Copied third-party practice questions
- Obsolete historical rules
- Correct answers that are consistently longer or more detailed than distractors

## 9. Automated content verification

### Important limitation

Ordinary unit tests cannot fully prove that a rewritten driving scenario is semantically correct or that only one answer is defensible. They can prove that an evidence quote exists on a cited page, that IDs are valid, and that the declared correct choice points to the intended fact. Calling those checks alone a complete semantic review would be false.

To remove the human review step without pretending tests can reason, use two layers:

1. Deterministic source and structure checks
2. A separate agent semantic-review pass performed in a fresh context from generation

All initial questions must pass both layers before they are written to the live bank with `status: verified`.

### Source extraction

The build process should:

1. Download the current official guide.
2. Save the original PDF under `sources/`.
3. Create a source manifest with URL, dates, page count, and SHA-256.
4. Extract text page by page while preserving PDF page numbers.
5. Render image-heavy pages containing signs, diagrams, or road markings.
6. Derive a fact ledger from the source before writing questions.

### Fact ledger

Each atomic source fact should include:

```json
{
  "fact_id": "intersections.uncontrolled.yield_left_driver",
  "topic": "intersections-and-right-of-way",
  "canonical_statement": "Canonical rule stated in plain language.",
  "source_refs": [
    {
      "pdf_page": 61,
      "printed_page": "55",
      "section": "Uncontrolled intersections",
      "exact_excerpt": "Exact supporting text from the guide."
    }
  ]
}
```

Questions reference one or more fact IDs. This creates a stable layer between the source document and question wording.

### Separate agent verification pass

Question generation and semantic verification must occur in separate passes.

The verifier should receive:

- The question and all choices
- The declared correct answer
- The explanation
- The referenced fact records
- Exact source excerpts
- Page images when visual material is involved

The verifier should reject any item that is:

- Unsupported
- Ambiguous
- Outdated
- Poorly worded
- Dependent on missing context
- Capable of having more than one reasonable answer
- Using a distractor that is also true under the stated scenario

The verification result should be stored with each item:

```json
{
  "status": "verified",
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
  }
}
```

### Deterministic validation gates

The app or build must reject the bank if any active item has:

- A duplicate concept, variant, or choice ID
- Fewer or more than four choices
- No correct answer or multiple declared correct answers
- A correct choice ID that does not exist
- Missing topic, explanation, fact reference, page, section, or evidence excerpt
- An evidence excerpt not found on the cited extracted page after whitespace normalization
- A missing image file
- A candidate or rejected status in the live bank
- An unknown topic or status
- A reference to a nonexistent fact
- Duplicate or near-duplicate question wording above the configured threshold
- Choices that normalize to the same text
- A practice-exam bank with fewer than 30 distinct verified concepts
- A failed semantic-review record

Generate a machine-readable and human-readable content audit report. The user is not required to approve it before launch.

## 10. Question schema

A practical structure is:

```json
{
  "concept_id": "intersections.uncontrolled.right_of_way.001",
  "topic": "intersections-and-right-of-way",
  "tags": ["right-of-way", "uncontrolled-intersection"],
  "status": "verified",
  "fact_ids": ["intersections.uncontrolled.yield_left_driver"],
  "explanation": "Plain-language explanation of the rule.",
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
    "review_batch": "initial-bank-v1"
  },
  "variants": [
    {
      "variant_id": "scenario-a",
      "prompt": "Question text here.",
      "image": null,
      "choices": [
        {
          "id": "a",
          "text": "First choice",
          "why_wrong": null
        },
        {
          "id": "b",
          "text": "Second choice",
          "why_wrong": "Reason this choice is wrong."
        },
        {
          "id": "c",
          "text": "Third choice",
          "why_wrong": "Reason this choice is wrong."
        },
        {
          "id": "d",
          "text": "Fourth choice",
          "why_wrong": "Reason this choice is wrong."
        }
      ],
      "correct_choice_id": "a"
    }
  ]
}
```

Answer choices should be shuffled at display time. Store the exact displayed order with every attempt.

## 11. Visual and interaction design

Design quality is part of the MVP, not a future cleanup task.

### Design direction

The agent should choose and implement a coherent visual system with:

- A calm, focused study atmosphere
- Subtle visual references to roads, signs, or navigation without copying government branding
- Strong hierarchy and generous spacing
- Large answer targets suitable for phones
- Clear correct and incorrect states using text, icons, and colour together
- A distinct but consistent visual treatment for study, feedback, and exam modes
- Small, purposeful motion rather than decorative animation everywhere
- Good empty, loading, error, and completed-session states
- A polished dashboard rather than a plain table of statistics

Use CSS variables and reusable components. Prefer system fonts and local assets so the app works without internet access.

### Required responsive checks

The agent should render and inspect the app at minimum at:

- 390 x 844 phone viewport
- 768 x 1024 tablet viewport
- 1440 x 900 desktop viewport

At each size:

- No horizontal scrolling
- No clipped choices or controls
- Primary actions remain visible
- Touch targets are comfortably sized
- Text remains readable without zooming
- Question images scale correctly
- Feedback is not communicated by colour alone
- Keyboard focus is visible
- Reduced-motion preference is respected

The agent should save representative screenshots under a development artifact directory and make its own visual corrections without waiting for approval.

### Core screens

#### Dashboard

Show:

- Due now
- Unseen concepts
- Recent first-attempt accuracy
- Weak topics
- Recent practice exam scores
- Optional test-date countdown
- Primary actions for Study and Practice Exam

#### Study

Show:

- Session progress
- Topic label
- Question or visual scenario
- Four large answer choices
- Feedback panel after answering
- Explanation and source page link
- Next action

#### Practice exam

Show:

- Question number out of 30
- Four choices
- Previous and next navigation if desired
- Clear unanswered-question status
- Submit confirmation
- No correctness feedback before submission

#### Results

Show:

- Score and pass result
- Topic breakdown
- Missed concepts
- Explanations and source links
- Actions to study missed concepts or return to dashboard

#### Settings

Show:

- Optional test date and time
- Default study-session length
- Export progress
- Import progress
- Reset progress with explicit confirmation

## 12. Technical architecture

Use a deliberately small stack:

- Python 3.12
- Flask
- Jinja templates
- Vanilla JavaScript
- Plain CSS
- Python `sqlite3`
- Waitress for LAN serving
- JSON or JSONL for version-controlled content
- Pytest for tests
- A reliable local PDF extraction process used during content generation

Do not add:

- React
- Vue
- Vite
- Tailwind build tooling
- Docker
- Redis
- An ORM
- User accounts
- Runtime AI calls
- Cloud databases
- External analytics
- A front-end build pipeline

A central SQLite database is preferable to browser `localStorage` because the learner may switch between a phone and computer.

### Suggested structure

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

### LAN launch

Run with an equivalent command:

```bash
waitress-serve --listen=0.0.0.0:8080 app:app
```

The README should explain how to:

- Create a virtual environment
- Install dependencies
- Initialize the database
- Run tests
- Run the content audit
- Launch the LAN server
- Find the host computer's LAN address
- Allow the port through the local firewall if needed
- Export and restore progress

Do not instruct the user to expose or port-forward the service to the public internet.

## 13. Minimal database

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

Store timestamps in UTC. Display them using `America/Edmonton`.

## 14. Tests that matter

### Scheduler and queue tests

- New correct answer is due in 30 minutes.
- New wrong answer is due in 5 minutes.
- A wrong answer cannot reappear before 5 other concept attempts.
- Both the time and intervening-attempt conditions are required.
- A later wrong answer moves the concept back 2 stages.
- Stage never drops below 0 or rises past the final interval.
- Test-date compression never schedules after the test.
- Overdue lapsed concepts outrank unseen concepts.
- The same concept or narrow topic is not repeated excessively.
- A frozen or injected clock is used. Tests must never sleep.

### Practice exam tests

- An exam contains exactly 30 questions.
- All 30 concept IDs are unique.
- Answer choices are shuffled without breaking answer mapping.
- Fewer than 30 verified concepts produces a clear error.
- No feedback endpoint reveals correctness before submission.
- Abandoned exams do not change scheduler state.
- Submitted exams update all attempts exactly once.
- 25 out of 30 is displayed as a pass.

### Content tests

- All live questions are marked `verified`.
- Every live question has a successful independent review record.
- Evidence excerpts match the cited extracted pages.
- Every fact and image reference resolves.
- Exactly four unique choices exist.
- Exactly one valid correct-choice ID exists.
- No duplicate IDs exist.
- No banned answer patterns exist.
- Near-duplicate prompts are detected.
- All required topic coverage thresholds are met.
- At least 30 distinct verified concepts are always available.

### Persistence tests

- Progress survives a server restart.
- Choice order and first answers are preserved.
- Export and import round-trip without data loss.
- Import rejects malformed or incompatible data without corrupting the database.
- Reset requires explicit confirmation and clears only learner state, not the question bank.

### Route and interface tests

- Core pages return successfully.
- Study submission cannot be duplicated by refresh or double-click.
- Exam submission is idempotent.
- Missing question or session IDs fail safely.
- HTML contains accessible labels and keyboard-operable controls.
- Mobile layouts have no obvious overflow at required viewports.

## 15. Implementation sequence

### Phase 1: Scaffold and source acquisition

- Create the Flask project and database initialization.
- Implement the source download and manifest script.
- Download the current 2026 guide.
- Extract page-preserving text and render visual pages.
- Add foundational tests.

### Phase 2: Fact ledger and initial verified bank

- Derive the topic taxonomy from the guide.
- Build the atomic fact ledger.
- Generate questions and variants in batches.
- Run independent agent semantic review for each batch.
- Mark only passed items as `verified`.
- Run deterministic content validation.
- Produce the content audit report.

### Phase 3: Scheduler and persistence

- Implement concept progress.
- Implement queue selection.
- Implement answer recording and idempotency.
- Implement test-date compression.
- Complete scheduler and database tests.

### Phase 4: Study and exam flows

- Build the study session.
- Build practice exams and results.
- Update scheduler state on submitted exams.
- Implement dashboard statistics and settings.

### Phase 5: Design pass

- Establish the visual system.
- Style all screens and all interaction states.
- Add useful icons and restrained motion.
- Render required mobile, tablet, and desktop screenshots.
- Correct visual problems without requesting approval.

### Phase 6: Final validation and LAN launch

- Run the complete test suite.
- Run the content audit.
- Verify that the live bank contains only verified items.
- Perform study and exam smoke tests.
- Confirm progress persistence and export/import.
- Launch through Waitress on the LAN.
- Update the README with exact local commands.

## 16. MVP acceptance criteria

The MVP is complete when:

- It runs locally and is reachable from another device on the LAN.
- It requires no internet connection after setup.
- It has at least 90 distinct verified concepts and can generate a 30-question exam without duplicates.
- Every live question has source evidence and a passed independent review record.
- The content validator and complete test suite pass.
- Study mode applies the approved short-term scheduler.
- Practice exam mode uses 30 questions and a 25-question pass mark.
- Progress survives restarts and can be exported.
- Phone, tablet, and desktop layouts have been visually inspected by the agent.
- The UI is polished enough to feel like a finished personal study tool rather than a prototype.
- No human question approval or design approval is required before use.

## 17. Explicitly out of scope

Do not add these to the first version:

- Multiple users
- Authentication
- Public hosting
- Cloud synchronization
- Native mobile apps
- Social features or leaderboards
- AI-generated questions at runtime
- Voice input
- Full question-editor or review workflow
- Third-party question scraping
- An Anki-compatible scheduler
- Exact emulation of undocumented government test weighting
- A countdown timer
- Complex gamification
- Notifications outside the web app

A full review and editing tool may be added later when more question sources are available.

## 18. Realistic scope

The application shell, scheduler, database, exam flow, and design are a few-hour coding project for an effective agent. Source extraction, question generation, semantic verification, and visual question preparation are the larger variable.

A realistic first target is one focused implementation session producing:

- The complete app
- A polished interface
- 90 to 120 verified concepts
- 120 to 180 variants
- A complete automated audit and test suite

The build should prefer a smaller bank that passes every quality gate over a larger bank containing questionable questions.

## 19. Research and official references

Accessed August 11, 2026.

### Alberta sources

1. [Alberta Driver's Guide: Cars and Light Trucks](https://open.alberta.ca/publications/drivers-guide)
2. [Direct 2026 Driver's Guide PDF](https://open.alberta.ca/dataset/387f4e8a-6c0a-456a-ab31-995aadaf1f2b/resource/5babee5c-040d-4e41-981a-04f22e839aac/download/tec-drivers-guide-2026.pdf)
3. [Driver's knowledge test](https://www.alberta.ca/drivers-knowledge-test)
4. [Get a Class 7 learner's licence](https://www.alberta.ca/class-7-learners-licence)
5. [Driver guides overview](https://www.alberta.ca/driver-guides-overview-and-pdf-versions)
6. [Archived 2006 Electronic Knowledge Test backgrounder](https://www.alberta.ca/release.cfm?xID=202103F7DC79E-F964-FF01-61372CD17F922307)
7. [AMA Alberta Learner's Licence Practice Exam](https://ama.ab.ca/registries/auto/drivers-licences/class-7-learners/practice-exam)

### Learning research

1. Rawson and Dunlosky, [Successive Relearning: An Underexplored but Potent Technique for Obtaining and Maintaining Knowledge](https://journals.sagepub.com/doi/abs/10.1177/09637214221100484)
2. Rawson and Dunlosky, [Optimizing schedules of retrieval practice for durable and efficient learning](https://pubmed.ncbi.nlm.nih.gov/21707204/)
3. Roediger and Butler, [The critical role of retrieval practice in long-term retention](https://pubmed.ncbi.nlm.nih.gov/20951630/)
4. Smith and Karpicke, [Retrieval practice with short-answer, multiple-choice, and hybrid tests](https://pubmed.ncbi.nlm.nih.gov/24059563/)
5. Adesope, Trevisan, and Sundararajan, [Rethinking the Use of Tests: A Meta-Analysis of Practice Testing](https://journals.sagepub.com/doi/abs/10.3102/0034654316689306)

The exact scheduling intervals in this plan are a deliberately simple product heuristic for a short test-preparation window. The research supports retrieval, feedback, spacing, and repeated relearning, not one uniquely correct set of minute-by-minute intervals for Alberta permit study.
