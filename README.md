# LegacyLift

**A team of AI agents that migrates COBOL programs to Java Spring Boot microservices, and proves the Java behaves exactly like the COBOL.**

Banks, insurers and governments still run billions of lines of COBOL. Rewriting it by hand is slow and risky, because the business rules are buried in decades-old code. LegacyLift splits the job across five specialised agents, each powered by Claude:

| Agent | Job | Output |
|---|---|---|
| **Analyzer** | Reads the COBOL and explains every business rule in plain language | `ANALYSIS.md`, `analysis.json` |
| **Architect** | Designs the Spring Boot service: entities, services, Kafka topics | `architecture.json` |
| **Translator** | Writes the complete Maven / Spring Boot 3 / Java 21 project | `service/` |
| **Tester** | Designs edge-case inputs and writes JUnit 5 tests per business rule | `service/src/test/` |
| **Reviewer** | Reviews code + build results and sends work back until it's right | `review-N.json`, `REPORT.md` |

## How it proves equivalence

LegacyLift doesn't trust the model's word. It **compiles and runs the original COBOL with GnuCOBOL**, feeds it every test input, and records the output as a *golden master*. The generated Java must reproduce those outputs **byte for byte**: same columns, same rounding, same `Z,ZZZ,ZZ9.99` number editing.

```
PAYROLL.cbl
    │
    ▼
Analyzer ───► business rules (JSON)
    │
    ▼
Architect ──► services, entities, Kafka topics (JSON)
    │
    ▼
Translator ─► Spring Boot project ◄─────────────┐
    │                                             │ review issues
    ▼                                             │ + failing tests
Tester ─────► JUnit tests + inputs               │
    │            │                                │
    │            ▼                                │
    │       GnuCOBOL runs the original ─► golden outputs
    ▼                                             │
mvn test ──► Reviewer ── approved? ── no ────────┘
                 │ yes
                 ▼
        output/payroll/service/
```

A run is approved only when the Reviewer approves **and** `mvn test` passes, golden-master tests included. The loop stops after `--max-rounds` (default 3).

## Tech stack

- **Agents:** Python 3.11+, [Anthropic Python SDK](https://github.com/anthropics/anthropic-sdk-python), Claude Opus 5.5 with structured outputs (Pydantic) for every hand-off
- **CLI:** Typer + Rich
- **Generated code:** Java 21, Spring Boot 3.3, Spring Data JPA, Spring Kafka, JUnit 5, AssertJ, Maven
- **Verification:** GnuCOBOL 3 + golden-master testing
- **Sandbox:** Docker image with GnuCOBOL, JDK 21 and Maven, so model-written code never runs directly on your machine

## Quick start

Requirements: Python 3.11+, [uv](https://docs.astral.sh/uv/), Docker, and an Anthropic API key.

```bash
git clone https://github.com/rchaymae/LegacyLift.git
cd LegacyLift
uv sync
cp .env.example .env        # then put your ANTHROPIC_API_KEY in .env
uv run legacylift sandbox   # builds the Docker sandbox image (once)
uv run legacylift migrate samples/payroll/PAYROLL.cbl --cases samples/payroll/cases
```

Results land in `output/payroll/`:

```
output/payroll/
├── ANALYSIS.md          business rules in plain English
├── REPORT.md            status, services, final review
├── analysis.json  architecture.json  review-1.json ...
├── build-1.log ...      Maven output per round
├── source/PAYROLL.cbl
└── service/             the generated Spring Boot project
```

No Docker? Install GnuCOBOL, JDK 21 and Maven and pass `--sandbox local`. Generated code then runs directly on your machine.

### Options

| Option | Default | Meaning |
|---|---|---|
| `--cases DIR` | none | Folder of `*.in` files to record against the COBOL, in addition to the Tester's inputs |
| `--out DIR` | `output` | Where run folders are written |
| `--sandbox` | `auto` | `docker`, `local`, or `auto` (Docker if the image exists) |
| `--max-rounds N` | `3` | Maximum build → review → fix rounds |
| `--model ID` | `claude-opus-5-5` | Claude model for every agent (or set `LEGACYLIFT_MODEL`) |

## The sample: `PAYROLL.cbl`

A classic weekly payroll batch job with traps that a naive translation gets wrong:

- overtime at 1.5× above 40 hours, with `ROUNDED` (half-up) arithmetic: 892.625 must become 892.63
- `COMP-3` packed decimals and implied decimals (`PIC 9(3)V99`)
- tax brackets with exact boundaries (500.00 is 10%, 500.40 is 20%)
- record validation with fixed-width reject messages, trailing spaces included
- edited output pictures like `Z,ZZZ,ZZ9.99`

## Current limits (v0.1)

- Programs must read input from standard input (`ASSIGN TO KEYBOARD`) and write their report with `DISPLAY`. Indexed files, `CALL`ed sub-programs, CICS and DB2 are on the roadmap.
- One COBOL program per run.

## Roadmap

- [ ] Sequential and indexed file I/O (`ASSIGN TO` named files)
- [ ] Copybook support
- [ ] Multi-program systems with `CALL`, split into several microservices
- [ ] Web UI to upload a program and watch the agents work live
- [ ] Cost and token report per agent

## Development

```bash
uv sync
uv run pytest        # unit tests use a fake LLM: no API key needed
uv run ruff check .
```

`test_golden.py` also runs the sample through GnuCOBOL when `cobc` is installed.

## Project layout

```
src/legacylift/
├── agents.py      the five agents and their prompts
├── models.py      typed hand-off documents (Pydantic)
├── pipeline.py    orchestration and the review loop
├── golden.py      golden-master recording with GnuCOBOL
├── sandbox.py     Docker / local execution
├── workspace.py   generated project on disk (path-safe writes)
├── llm.py         Claude client wrapper
├── cli.py         `legacylift` command
└── resources/Dockerfile
```
