from conftest import (
    FakeLLM,
    FakeSandbox,
    analysis,
    architecture,
    review,
    suite,
    translation,
)

from legacylift.pipeline import Pipeline


def make(answers, builds):
    llm = FakeLLM(answers)
    box = FakeSandbox(builds)
    return llm, box


def test_approved_first_round(tmp_path, sample):
    llm, box = make(
        {
            "Analyzer": [analysis()],
            "Architect": [architecture()],
            "Translator": [translation()],
            "Tester": [suite()],
            "Reviewer": [review(True)],
        },
        [True],
    )
    result = Pipeline(llm, box).run(sample, tmp_path)

    assert result.approved and result.iterations == 1
    service = result.run_dir / "service"
    assert (service / "pom.xml").exists()
    assert (service / "src/test/java/com/legacylift/payroll/ATest.java").exists()
    golden_test = service / "src/test/java/com/legacylift/payroll/batch/GoldenMasterTest.java"
    assert "BatchProgram.run" in golden_test.read_text()
    assert (result.run_dir / "ANALYSIS.md").exists()
    assert "APPROVED" in (result.run_dir / "REPORT.md").read_text()


def test_reviewer_sends_work_back_to_translator(tmp_path, sample):
    llm, box = make(
        {
            "Analyzer": [analysis()],
            "Architect": [architecture()],
            "Translator": [translation("class A { bug }"), translation("class A { fixed }")],
            "Tester": [suite()],
            "Reviewer": [review(False), review(True)],
        },
        [False, True],
    )
    result = Pipeline(llm, box).run(sample, tmp_path)

    assert result.approved and result.iterations == 2
    assert len(llm.prompts["Translator"]) == 2
    assert "<review_issues>" in llm.prompts["Translator"][1]
    java = result.run_dir / "service/src/main/java/com/legacylift/payroll/A.java"
    assert java.read_text() == "class A { fixed }"


def test_failing_build_is_never_approved(tmp_path, sample):
    llm, box = make(
        {
            "Analyzer": [analysis()],
            "Architect": [architecture()],
            "Translator": [translation(), translation()],
            "Tester": [suite()],
            "Reviewer": [review(True), review(True)],
        },
        [False, False],
    )
    result = Pipeline(llm, box, max_iterations=2).run(sample, tmp_path)

    assert not result.approved and result.iterations == 2


def test_test_issues_go_to_tester(tmp_path, sample):
    llm, box = make(
        {
            "Analyzer": [analysis()],
            "Architect": [architecture()],
            "Translator": [translation()],
            "Tester": [suite(), suite()],
            "Reviewer": [review(False, owner="tester"), review(True)],
        },
        [True, True],
    )
    result = Pipeline(llm, box).run(sample, tmp_path)

    assert result.approved
    assert len(llm.prompts["Tester"]) == 2
    assert len(llm.prompts["Translator"]) == 1


def test_stops_after_max_rounds(tmp_path, sample):
    llm, box = make(
        {
            "Analyzer": [analysis()],
            "Architect": [architecture()],
            "Translator": [translation()] * 3,
            "Tester": [suite()],
            "Reviewer": [review(False)] * 3,
        },
        [True, True, True],
    )
    result = Pipeline(llm, box, max_iterations=3).run(sample, tmp_path)

    assert not result.approved and result.iterations == 3
    assert len(llm.prompts["Translator"]) == 3  # first draft + 2 revisions
