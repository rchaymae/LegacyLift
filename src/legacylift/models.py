"""Typed hand-off documents passed between the agents.

Every agent returns one of these models through Claude's structured outputs, so the
next agent always receives validated JSON rather than free text.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Analyzer -------------------------------------------------------------------------


class BusinessRule(_Strict):
    id: str = Field(description="Short stable id such as BR-01")
    title: str
    description: str = Field(description="The rule in plain business language")
    cobol_reference: str = Field(description="Paragraph names / line hints where it lives")


class DataField(_Strict):
    name: str = Field(description="COBOL data name, e.g. EMP-HOURS")
    picture: str = Field(description="PIC clause and usage, e.g. 9(3)V99 COMP-3")
    meaning: str
    java_type: str = Field(description="Recommended Java type, e.g. BigDecimal (scale 2)")


class Analysis(_Strict):
    program_id: str
    summary: str = Field(description="What the program does, for a non-COBOL reader")
    inputs: list[str]
    outputs: list[str]
    business_rules: list[BusinessRule]
    data_fields: list[DataField]
    edge_cases: list[str] = Field(description="Tricky behaviour a migration must preserve")


# --- Architect ------------------------------------------------------------------------


class EntityField(_Strict):
    name: str
    java_type: str
    source: str = Field(description="COBOL field it comes from")


class Entity(_Strict):
    name: str
    fields: list[EntityField]


class Service(_Strict):
    name: str
    responsibility: str
    rules: list[str] = Field(description="Business rule ids this service implements")


class KafkaTopic(_Strict):
    name: str
    producer: str
    consumers: list[str]
    payload: str


class Architecture(_Strict):
    base_package: str = Field(description="Java base package, e.g. com.legacylift.payroll")
    artifact_id: str = Field(description="Maven artifactId, e.g. payroll-service")
    entities: list[Entity]
    services: list[Service]
    kafka_topics: list[KafkaTopic]
    rationale: str


# --- Translator / Tester --------------------------------------------------------------


class SourceFile(_Strict):
    path: str = Field(description="Path relative to the Maven project root")
    content: str


class Translation(_Strict):
    files: list[SourceFile] = Field(description="New or changed files only")
    notes: str


class CaseInput(_Strict):
    name: str = Field(description="File-name-safe id, e.g. overtime_boundary")
    purpose: str
    stdin: str = Field(description="Exact program input, one record per line")


class VerificationSuite(_Strict):
    inputs: list[CaseInput] = Field(description="Extra inputs to record against the COBOL")
    files: list[SourceFile] = Field(description="JUnit 5 test files under src/test/java")
    notes: str


# --- Reviewer -------------------------------------------------------------------------


class ReviewIssue(_Strict):
    severity: Literal["blocker", "major", "minor"]
    owner: Literal["translator", "tester"] = Field(
        description="Who must fix it: translator for main code, tester for test code"
    )
    file: str
    problem: str
    fix: str


class Review(_Strict):
    approved: bool
    summary: str
    issues: list[ReviewIssue]
