"""Runs the agent team: Analyzer -> Architect -> Translator -> Tester -> Reviewer loop."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import golden
from .agents import Analyzer, Architect, Reviewer, Tester, Translator
from .llm import LLM
from .models import Analysis, Architecture, Review, SourceFile
from .sandbox import Sandbox
from .workspace import Project

Step = Callable[[str], None]


@dataclass
class RunResult:
    run_dir: Path
    analysis: Analysis
    architecture: Architecture
    approved: bool
    build_ok: bool
    iterations: int
    golden_cases: int
    reviews: list[Review] = field(default_factory=list)


class Pipeline:
    def __init__(
        self,
        llm: LLM,
        sandbox: Sandbox,
        max_iterations: int = 3,
        on_step: Step | None = None,
    ) -> None:
        self.llm = llm
        self.sandbox = sandbox
        self.max_iterations = max_iterations
        self.step = on_step or (lambda _msg: None)
        self.analyzer = Analyzer(llm)
        self.architect = Architect(llm)
        self.translator = Translator(llm)
        self.tester = Tester(llm)
        self.reviewer = Reviewer(llm)

    def run(self, cobol_path: Path, out_root: Path, cases_dir: Path | None = None) -> RunResult:
        run_dir = (out_root / cobol_path.stem.lower()).resolve()
        if run_dir.exists():
            shutil.rmtree(run_dir)
        (run_dir / "source").mkdir(parents=True)
        source_copy = run_dir / "source" / cobol_path.name
        shutil.copy2(cobol_path, source_copy)
        cobol = cobol_path.read_text(encoding="utf-8", errors="replace")
        project = Project(run_dir / "service")

        # 1. Analyzer
        self.step("Analyzer: reading the COBOL and extracting business rules")
        analysis = self.analyzer.run(cobol)
        _save(run_dir / "analysis.json", analysis)
        (run_dir / "ANALYSIS.md").write_text(render_analysis(analysis), encoding="utf-8")

        # 2. Architect
        self.step("Architect: designing the Spring Boot service")
        arch = self.architect.run(cobol, analysis)
        _save(run_dir / "architecture.json", arch)

        # 3. Translator
        self.step("Translator: writing the Java project")
        project.write(self.translator.run(cobol, analysis, arch).files)

        # 4. Tester: extra inputs + unit tests, then golden masters from the real COBOL
        self.step("Tester: designing test inputs and JUnit tests")
        user_cases = golden.load_cases(cases_dir)
        suite = self.tester.run(
            cobol, analysis, arch, project.main_files(), [c.name for c in user_cases]
        )
        project.write(_only_tests(suite.files))
        cases = self._record_golden(source_copy, run_dir, user_cases + suite.inputs)
        golden.write_golden(project.root, cases)
        path, src = golden.golden_master_test(arch.base_package)
        project.write([SourceFile(path=path, content=src)])

        # 5. Build, review, and loop back to the Translator / Tester until approved
        reviews: list[Review] = []
        approved = build_ok = False
        iteration = 0
        for iteration in range(1, self.max_iterations + 1):
            self.step(f"Build: compiling and running tests (round {iteration})")
            build = self.sandbox.run(["mvn", "-B", "-ntp", "test"], cwd=project.root)
            build_ok = build.ok
            (run_dir / f"build-{iteration}.log").write_text(build.log(10**9), encoding="utf-8")

            self.step(f"Reviewer: checking the migration (round {iteration})")
            review = self.reviewer.run(
                cobol, analysis, arch, project.files(), build.ok, build.log()
            )
            reviews.append(review)
            _save(run_dir / f"review-{iteration}.json", review)

            approved = review.approved and build.ok
            if approved or iteration == self.max_iterations:
                break

            if any(i.owner == "translator" for i in review.issues) or not build.ok:
                self.step("Translator: fixing review findings")
                fix = self.translator.revise(
                    cobol, analysis, arch, project.files(), review, build.log()
                )
                project.write(_only_main(fix.files))
            if any(i.owner == "tester" for i in review.issues):
                self.step("Tester: fixing test findings")
                fix_tests = self.tester.run(
                    cobol, analysis, arch, project.main_files(), [], review, project.test_files()
                )
                project.write(_only_tests(fix_tests.files))

        result = RunResult(
            run_dir=run_dir,
            analysis=analysis,
            architecture=arch,
            approved=approved,
            build_ok=build_ok,
            iterations=iteration,
            golden_cases=len(cases),
            reviews=reviews,
        )
        (run_dir / "REPORT.md").write_text(render_report(result), encoding="utf-8")
        return result

    def _record_golden(self, source: Path, run_dir: Path, inputs) -> list[golden.GoldenCase]:
        if not self.sandbox.has("cobc"):
            self.step("GnuCOBOL not found: skipping golden-master recording")
            return []
        self.step("GnuCOBOL: compiling the original and recording golden outputs")
        compiled = golden.compile_cobol(self.sandbox, source, run_dir)
        if not compiled.ok:
            self.step("GnuCOBOL could not compile the program: skipping golden masters")
            (run_dir / "cobc.log").write_text(compiled.log(), encoding="utf-8")
            return []
        return golden.record(self.sandbox, run_dir, inputs)


def _only_tests(files: list[SourceFile]) -> list[SourceFile]:
    return [f for f in files if f.path.startswith("src/test/") and "GoldenMaster" not in f.path]


def _only_main(files: list[SourceFile]) -> list[SourceFile]:
    return [f for f in files if not f.path.startswith("src/test/")]


def _save(path: Path, model) -> None:
    path.write_text(json.dumps(model.model_dump(), indent=2), encoding="utf-8")


def render_analysis(a: Analysis) -> str:
    lines = [f"# {a.program_id}: business analysis", "", a.summary, "", "## Business rules", ""]
    for r in a.business_rules:
        lines += [f"### {r.id}: {r.title}", "", r.description, ""]
        lines += [f"*COBOL:* {r.cobol_reference}", ""]
    lines += ["## Data fields", "", "| Field | PIC | Meaning | Java type |", "|---|---|---|---|"]
    lines += [f"| {f.name} | `{f.picture}` | {f.meaning} | {f.java_type} |" for f in a.data_fields]
    lines += ["", "## Edge cases", ""] + [f"- {e}" for e in a.edge_cases]
    return "\n".join(lines) + "\n"


def render_report(r: RunResult) -> str:
    arch = r.architecture
    status = "APPROVED" if r.approved else "NOT APPROVED"
    lines = [
        f"# LegacyLift report: {r.analysis.program_id}",
        "",
        f"**Status:** {status} after {r.iterations} round(s). "
        f"Build and tests: {'passing' if r.build_ok else 'failing'}. "
        f"Golden-master cases recorded from COBOL: {r.golden_cases}.",
        "",
        "## Services",
        "",
    ]
    lines += [f"- **{s.name}**: {s.responsibility} ({', '.join(s.rules)})" for s in arch.services]
    if arch.kafka_topics:
        lines += ["", "## Kafka topics", ""]
        lines += [
            f"- `{t.name}`: {t.producer} -> {', '.join(t.consumers)} ({t.payload})"
            for t in arch.kafka_topics
        ]
    if r.reviews:
        last = r.reviews[-1]
        lines += ["", "## Final review", "", last.summary, ""]
        lines += [f"- [{i.severity}] `{i.file}`: {i.problem}" for i in last.issues]
    return "\n".join(lines) + "\n"
