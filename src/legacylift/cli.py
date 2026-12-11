"""Command-line interface: `legacylift migrate PAYROLL.cbl`."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

from . import __version__
from .llm import ClaudeLLM
from .pipeline import Pipeline
from .sandbox import build_image, make_sandbox

app = typer.Typer(help="A team of AI agents that migrates COBOL to Java Spring Boot.")
console = Console()


@app.command()
def migrate(
    cobol_file: Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)],
    cases: Annotated[
        Path | None, typer.Option(help="Folder of *.in input files to record against the COBOL")
    ] = None,
    out: Annotated[Path, typer.Option(help="Where run folders are written")] = Path("output"),
    sandbox: Annotated[
        str, typer.Option(help="auto, docker or local: where generated code runs")
    ] = "auto",
    max_rounds: Annotated[int, typer.Option(help="Max Reviewer -> Translator rounds")] = 3,
    model: Annotated[str | None, typer.Option(help="Claude model id for every agent")] = None,
) -> None:
    """Migrate one COBOL program to a Spring Boot project."""
    load_dotenv()
    if sandbox not in ("auto", "docker", "local"):
        raise typer.BadParameter("sandbox must be auto, docker or local")
    kind: Literal["auto", "docker", "local"] = sandbox  # type: ignore[assignment]

    out_dir = out.resolve()
    box = make_sandbox(kind, out_dir / cobol_file.stem.lower())
    if box.name == "local":
        console.print(
            "[yellow]Running generated code on this machine (no Docker sandbox). "
            "Run `legacylift sandbox` once to build the sandbox image.[/yellow]"
        )

    status = console.status("Starting")

    def on_text(agent: str, chars: int) -> None:
        status.update(f"{agent}: writing ({chars:,} characters)")

    def on_step(msg: str) -> None:
        console.print(f"[cyan]>[/cyan] {msg}")
        status.update(msg)

    llm = ClaudeLLM(model=model, on_text=on_text)
    with status:
        result = Pipeline(llm, box, max_iterations=max_rounds, on_step=on_step).run(
            cobol_file, out_dir, cases
        )

    table = Table(show_header=False)
    table.add_row("Program", result.analysis.program_id)
    table.add_row("Business rules", str(len(result.analysis.business_rules)))
    table.add_row("Services", ", ".join(s.name for s in result.architecture.services))
    table.add_row("Golden cases", str(result.golden_cases))
    table.add_row("Build and tests", "passing" if result.build_ok else "failing")
    table.add_row(
        "Review",
        f"{'approved' if result.approved else 'not approved'} after {result.iterations} round(s)",
    )
    table.add_row("Tokens", f"{llm.usage.input_tokens:,} in / {llm.usage.output_tokens:,} out")
    table.add_row("Output", str(result.run_dir))
    console.print(table)
    raise typer.Exit(0 if result.approved else 1)


@app.command(name="sandbox")
def sandbox_cmd() -> None:
    """Build the Docker sandbox image (GnuCOBOL + JDK 21 + Maven)."""
    with console.status("Building legacylift-sandbox image"):
        result = build_image()
    if not result.ok:
        console.print(result.log())
        raise typer.Exit(1)
    console.print("[green]Sandbox image ready.[/green]")


@app.command()
def version() -> None:
    """Print the LegacyLift version."""
    console.print(__version__)
