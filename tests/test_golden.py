import shutil
from pathlib import Path

import pytest

from legacylift import golden
from legacylift.models import CaseInput
from legacylift.sandbox import LocalSandbox

CASES = Path(__file__).resolve().parents[1] / "samples" / "payroll" / "cases"

needs_cobc = pytest.mark.skipif(shutil.which("cobc") is None, reason="GnuCOBOL not installed")


def test_safe_name():
    assert golden.safe_name("over time/../x") == "over_time_x"
    assert golden.safe_name("***") == "case"


def test_load_cases():
    names = [c.name for c in golden.load_cases(CASES)]
    assert names == ["basic", "edge"]


@needs_cobc
def test_records_real_cobol_output(tmp_path, sample):
    src = tmp_path / sample.name
    shutil.copy(sample, src)
    box = LocalSandbox()
    assert golden.compile_cobol(box, src, tmp_path).ok

    cases = golden.record(
        box,
        tmp_path,
        [CaseInput(name="one", purpose="", stdin=("00102Bob Chen            0455001850H"))],
    )

    assert len(cases) == 1
    # 40h * 18.50 + 5.5h * 18.50 * 1.5 = 892.625 -> ROUNDED (half up) -> 892.63
    assert "GROSS       892.63 TAX       178.53 NET       714.10" in cases[0].expected
    assert cases[0].expected.rstrip("\n").splitlines()[-1].startswith("TOTALS       1 PAID")
