from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import pytest

from legacylift.llm import Usage
from legacylift.models import (
    Analysis,
    Architecture,
    BusinessRule,
    Review,
    ReviewIssue,
    Service,
    SourceFile,
    Translation,
    VerificationSuite,
)
from legacylift.sandbox import Result

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "payroll" / "PAYROLL.cbl"


class FakeLLM:
    """Returns queued answers per agent and records every prompt it was sent."""

    def __init__(self, answers: dict[str, list]) -> None:
        self.answers = {k: list(v) for k, v in answers.items()}
        self.prompts: dict[str, list[str]] = defaultdict(list)
        self.usage = Usage()

    def structured(self, *, agent, system, prompt, schema, effort):
        self.prompts[agent].append(prompt)
        answer = self.answers[agent].pop(0)
        assert isinstance(answer, schema)
        return answer


class FakeSandbox:
    name = "fake"

    def __init__(self, build_results: list[bool], cobc: bool = False) -> None:
        self.build_results = list(build_results)
        self.cobc = cobc
        self.commands: list[list[str]] = []

    def run(self, cmd, cwd, stdin=None, timeout=900):
        self.commands.append(cmd)
        if cmd[0] == "mvn":
            ok = self.build_results.pop(0)
            return Result(0 if ok else 1, "BUILD", "" if ok else "Tests run: 3, Failures: 1")
        return Result(0, "", "")

    def has(self, tool):
        return self.cobc


def analysis() -> Analysis:
    return Analysis(
        program_id="PAYROLL",
        summary="Weekly payroll.",
        inputs=["employee records"],
        outputs=["pay lines"],
        business_rules=[
            BusinessRule(id="BR-01", title="Overtime", description="1.5x", cobol_reference="CALC")
        ],
        data_fields=[],
        edge_cases=["rounding"],
    )


def architecture() -> Architecture:
    return Architecture(
        base_package="com.legacylift.payroll",
        artifact_id="payroll-service",
        entities=[],
        services=[Service(name="PayService", responsibility="pay", rules=["BR-01"])],
        kafka_topics=[],
        rationale="one service",
    )


def translation(content: str = "class A {}") -> Translation:
    return Translation(
        files=[
            SourceFile(path="pom.xml", content="<project/>"),
            SourceFile(path="src/main/java/com/legacylift/payroll/A.java", content=content),
        ],
        notes="",
    )


def suite() -> VerificationSuite:
    return VerificationSuite(
        inputs=[],
        files=[SourceFile(path="src/test/java/com/legacylift/payroll/ATest.java", content="t")],
        notes="",
    )


def review(approved: bool, owner: str = "translator") -> Review:
    issues = (
        []
        if approved
        else [ReviewIssue(severity="blocker", owner=owner, file="A.java", problem="p", fix="f")]
    )
    return Review(approved=approved, summary="s", issues=issues)


@pytest.fixture
def sample() -> Path:
    return SAMPLE
