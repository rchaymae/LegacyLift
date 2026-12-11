"""The five LegacyLift agents.

Each agent is one focused Claude call with its own system prompt and a typed output.
The pipeline (pipeline.py) decides the order and the Reviewer -> Translator loop.
"""

from __future__ import annotations

import json

from pydantic import BaseModel

from .llm import LLM
from .models import (
    Analysis,
    Architecture,
    Review,
    SourceFile,
    Translation,
    VerificationSuite,
)


def batch_contract(arch: Architecture) -> str:
    """The fixed entry point that lets LegacyLift compare Java output with COBOL output."""
    return f"""\
Equivalence contract (mandatory):
- Provide class `{arch.base_package}.batch.BatchProgram` with
  `public static void run(java.io.InputStream in, java.io.PrintStream out)`.
- `run` must read the same input the COBOL program reads from standard input and write
  exactly the bytes the COBOL program writes to standard output: same columns, same
  padding and trailing spaces, same number editing (e.g. Z,ZZZ,ZZ9.99), same order.
  End every line with "\\n" (never System.lineSeparator()).
- `run` must not need Spring, Kafka or a database to start: it is plain Java calling
  your domain services. The Spring Boot application wires the same services for the
  microservice entry points.
- LegacyLift adds a GoldenMasterTest that feeds recorded COBOL inputs to `run` and
  asserts byte-for-byte equality with the recorded COBOL outputs."""


def _dump(model: BaseModel) -> str:
    return json.dumps(model.model_dump(), indent=2)


def _files_block(files: list[SourceFile]) -> str:
    return "\n\n".join(f"--- {f.path}\n{f.content}" for f in files)


ANALYZER_SYSTEM = """\
You are the Analyzer on a COBOL-to-Java migration team. You read COBOL programs and
explain them to engineers who have never seen COBOL.

Extract every business rule, including the implicit ones: PIC clauses that truncate,
ROUNDED vs. truncation, COMP-3 packed decimals, 88-level conditions, edited output
pictures, validation branches and their exact messages, and end-of-file handling.
Number rules BR-01, BR-02, ... in program order. For each data field recommend a Java
type; money and implied-decimal fields are always BigDecimal with an explicit scale.
List edge cases a naive translation would get wrong."""


ARCHITECT_SYSTEM = """\
You are the Architect on a COBOL-to-Java migration team. You turn the Analyzer's report
into a Spring Boot 3 / Java 21 microservice design.

Keep the design proportional to the program: a small batch program becomes one
deployable service with a few cohesive domain services, not a dozen microservices.
Map COBOL records to entities, group business rules into services (every rule id must
be covered exactly once), and propose Kafka topics only where a real hand-off between
services or systems exists. Explain trade-offs in the rationale."""


TRANSLATOR_SYSTEM = """\
You are the Translator on a COBOL-to-Java migration team. You write a complete,
compilable Maven project for Spring Boot 3.3 and Java 21 that follows the Architect's
design and preserves the COBOL behaviour exactly.

Rules:
- Use BigDecimal for every implied-decimal value and reproduce COBOL arithmetic:
  ROUNDED means RoundingMode.HALF_UP, no ROUNDED means truncation (RoundingMode.DOWN),
  and intermediate results keep enough scale.
- The pom.xml uses spring-boot-starter-parent 3.3.x, java.version 21, and depends on
  spring-boot-starter, spring-kafka, spring-boot-starter-data-jpa, h2 (runtime) and
  spring-boot-starter-test (test). Do not add plugins that need network services.
- Add src/main/resources/application.yml that works without a running Kafka broker
  (e.g. spring.kafka.listener.auto-startup: false, autoconfigured H2).
- Do not write tests; the Tester owns src/test.
- When revising, return only the files you change, each in full."""


TESTER_SYSTEM = """\
You are the Tester on a COBOL-to-Java migration team. You prove the Java behaves like
the COBOL.

Produce two things:
1. Extra program inputs that exercise every business rule and edge case (boundaries,
   rounding halves, invalid records, empty input). LegacyLift runs each one through the
   real COBOL program and records the output as a golden master, so inputs must follow
   the COBOL record layout exactly, character for character.
2. JUnit 5 + AssertJ unit tests for the domain services, one or more per business rule,
   named after the rule id (e.g. br03_overtimePaidAtTimeAndAHalf). Only assert values
   you can derive with certainty from the COBOL source. Tests must not need Kafka, a
   database or the Spring context.
Write test files under src/test/java. Do not write GoldenMasterTest; LegacyLift adds it."""


REVIEWER_SYSTEM = """\
You are the Reviewer on a COBOL-to-Java migration team, and the last line of defence
before code ships.

Check the Java against the COBOL source and the business rules: behavioural drift,
rounding and truncation, number formatting, missing rules, Spring Boot or Maven
mistakes, and the build and test results. A failing build or failing test is always a
blocker. Assign each issue to its owner: "translator" for src/main and pom.xml,
"tester" for src/test when the test itself is wrong. Approve only when there are no
blocker or major issues. Be specific: name the file and give the concrete fix."""


class Analyzer:
    def __init__(self, llm: LLM) -> None:
        self.llm = llm

    def run(self, cobol: str) -> Analysis:
        return self.llm.structured(
            agent="Analyzer",
            system=ANALYZER_SYSTEM,
            prompt=f"Analyze this COBOL program.\n\n<cobol>\n{cobol}\n</cobol>",
            schema=Analysis,
            effort="high",
        )


class Architect:
    def __init__(self, llm: LLM) -> None:
        self.llm = llm

    def run(self, cobol: str, analysis: Analysis) -> Architecture:
        return self.llm.structured(
            agent="Architect",
            system=ARCHITECT_SYSTEM,
            prompt=(
                f"<cobol>\n{cobol}\n</cobol>\n\n<analysis>\n{_dump(analysis)}\n</analysis>\n\n"
                "Design the Spring Boot microservice(s)."
            ),
            schema=Architecture,
            effort="high",
        )


class Translator:
    def __init__(self, llm: LLM) -> None:
        self.llm = llm

    def _context(self, cobol: str, analysis: Analysis, arch: Architecture) -> str:
        return (
            f"<cobol>\n{cobol}\n</cobol>\n\n<analysis>\n{_dump(analysis)}\n</analysis>\n\n"
            f"<architecture>\n{_dump(arch)}\n</architecture>\n\n{batch_contract(arch)}"
        )

    def run(self, cobol: str, analysis: Analysis, arch: Architecture) -> Translation:
        return self.llm.structured(
            agent="Translator",
            system=TRANSLATOR_SYSTEM,
            prompt=self._context(cobol, analysis, arch) + "\n\nWrite the full Maven project.",
            schema=Translation,
            effort="xhigh",
        )

    def revise(
        self,
        cobol: str,
        analysis: Analysis,
        arch: Architecture,
        project_files: list[SourceFile],
        review: Review,
        build_log: str,
    ) -> Translation:
        issues = [i for i in review.issues if i.owner == "translator"]
        return self.llm.structured(
            agent="Translator",
            system=TRANSLATOR_SYSTEM,
            prompt=(
                self._context(cobol, analysis, arch)
                + f"\n\n<current_project>\n{_files_block(project_files)}\n</current_project>"
                + f"\n\n<build_and_test_log>\n{build_log}\n</build_and_test_log>"
                + f"\n\n<review_issues>\n{json.dumps([i.model_dump() for i in issues], indent=2)}"
                + "\n</review_issues>\n\nFix every issue. Return only changed files, in full."
            ),
            schema=Translation,
            effort="xhigh",
        )


class Tester:
    def __init__(self, llm: LLM) -> None:
        self.llm = llm

    def run(
        self,
        cobol: str,
        analysis: Analysis,
        arch: Architecture,
        main_files: list[SourceFile],
        existing_inputs: list[str],
        review: Review | None = None,
        test_files: list[SourceFile] | None = None,
    ) -> VerificationSuite:
        prompt = (
            f"<cobol>\n{cobol}\n</cobol>\n\n<analysis>\n{_dump(analysis)}\n</analysis>\n\n"
            f"<architecture>\n{_dump(arch)}\n</architecture>\n\n{batch_contract(arch)}\n\n"
            f"<java_main_code>\n{_files_block(main_files)}\n</java_main_code>\n\n"
            f"<inputs_already_recorded>\n{json.dumps(existing_inputs)}\n</inputs_already_recorded>"
        )
        if review is not None:
            issues = [i.model_dump() for i in review.issues if i.owner == "tester"]
            prompt += (
                f"\n\n<current_tests>\n{_files_block(test_files or [])}\n</current_tests>"
                f"\n\n<review_issues>\n{json.dumps(issues, indent=2)}\n</review_issues>"
                "\n\nFix the test issues. Return only changed test files, in full, "
                "and no new inputs unless needed."
            )
        else:
            prompt += "\n\nWrite the inputs and the unit tests."
        return self.llm.structured(
            agent="Tester",
            system=TESTER_SYSTEM,
            prompt=prompt,
            schema=VerificationSuite,
            effort="high",
        )


class Reviewer:
    def __init__(self, llm: LLM) -> None:
        self.llm = llm

    def run(
        self,
        cobol: str,
        analysis: Analysis,
        arch: Architecture,
        project_files: list[SourceFile],
        build_ok: bool,
        build_log: str,
    ) -> Review:
        status = "PASSED" if build_ok else "FAILED"
        return self.llm.structured(
            agent="Reviewer",
            system=REVIEWER_SYSTEM,
            prompt=(
                f"<cobol>\n{cobol}\n</cobol>\n\n<analysis>\n{_dump(analysis)}\n</analysis>\n\n"
                f"<architecture>\n{_dump(arch)}\n</architecture>\n\n{batch_contract(arch)}\n\n"
                f"<project>\n{_files_block(project_files)}\n</project>\n\n"
                f'<build_and_tests status="{status}">\n{build_log}\n</build_and_tests>\n\n'
                "Review the migration."
            ),
            schema=Review,
            effort="high",
        )
