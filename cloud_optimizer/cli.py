"""Menu-driven command-line interface.

Run interactively::

    python cost_optimizer.py

or non-interactively (handy for demos and CI)::

    python cost_optimizer.py --run samples/food_delivery/project_description.txt
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.logging import RichHandler
from rich.markup import escape
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table

from .config import Settings
from .exceptions import CostOptimizerError, LLMResponseError
from .llm_client import create_llm_client
from .pipeline import CostOptimizerPipeline
from .report_exporter import export_report

console = Console()

MENU = (
    ("1", "Enter a new project description"),
    ("2", "Run complete cost analysis"),
    ("3", "View recommendations"),
    ("4", "Export report"),
    ("5", "View cost summary"),
    ("0", "Exit"),
)
LOG_FILE = "optimizer.log"


def _inr(value: Any) -> str:
    return f"INR {float(value):,.0f}"


# --------------------------------------------------------------------------- #
# Rendering helpers
# --------------------------------------------------------------------------- #

def show_profile(profile: dict[str, Any]) -> None:
    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_row("[bold]Name[/]", escape(profile["name"]))
    budget = profile["budget_inr_per_month"]
    table.add_row("[bold]Budget[/]", f"{_inr(budget)} / month" if budget else "Not specified")
    table.add_row("[bold]Description[/]", escape(profile["description"]))
    for role, tech in profile["tech_stack"].items():
        table.add_row(f"[bold]{escape(role.title())}[/]", escape(tech))
    nfrs = ", ".join(profile["non_functional_requirements"]) or "None stated"
    table.add_row("[bold]Non-functional[/]", escape(nfrs))
    console.print(Panel(table, title="Project profile", border_style="cyan"))


def show_summary(report: dict[str, Any]) -> None:
    analysis, summary = report["analysis"], report["summary"]
    total = float(analysis["total_monthly_cost"])
    over = analysis["is_over_budget"]
    variance = float(analysis["budget_variance"])

    overview = Table(show_header=False, box=None, padding=(0, 2))
    overview.add_row("Billing month(s)", ", ".join(analysis["billing_months"]))
    overview.add_row("Total monthly cost", f"[bold]{_inr(total)}[/]")
    overview.add_row("Budget", _inr(analysis["budget"]) if analysis["budget"] else "Not specified")
    if analysis["budget"]:
        status = (f"[red]Over budget by {_inr(variance)}[/]" if over
                  else f"[green]Within budget ({_inr(-variance)} headroom)[/]")
        overview.add_row("Budget status", status)
    overview.add_row("Recommendations", str(summary["recommendations_count"]))
    overview.add_row("Achievable savings", f"[green]{_inr(summary['estimated_achievable_savings'])}[/] / month")
    overview.add_row("Projected monthly cost", _inr(summary["projected_monthly_cost"]))
    console.print(Panel(overview, title=escape(report["project_name"]), border_style="cyan"))

    services = Table(title="Cost by service", title_justify="left")
    services.add_column("Service")
    services.add_column("Monthly cost", justify="right")
    services.add_column("Share", justify="right")
    services.add_column("")
    high_cost = analysis["high_cost_services"]
    for service, cost in analysis["service_costs"].items():
        share = float(cost) / total * 100 if total else 0
        flag = "[yellow]high cost[/]" if service in high_cost else ""
        services.add_row(escape(service), _inr(cost), f"{share:.1f}%", flag)
    console.print(services)


def show_recommendations(report: dict[str, Any]) -> None:
    recs = report["recommendations"]
    table = Table(
        title=f"Recommendations for {escape(report['project_name'])}", title_justify="left", expand=True
    )
    table.add_column("#", justify="right")
    table.add_column("Recommendation", min_width=24, ratio=3)
    table.add_column("Service", ratio=1, overflow="fold")
    table.add_column("Savings/mo", justify="right", no_wrap=True)
    table.add_column("Effort/Risk", no_wrap=True)
    table.add_column("Providers", ratio=1, overflow="fold")
    for i, rec in enumerate(recs, start=1):
        table.add_row(
            str(i),
            escape(rec["title"]),
            escape(rec["service"]),
            f"[green]{_inr(rec['potential_savings'])}[/]",
            f"{rec['implementation_effort']}/{rec['risk_level']}",
            escape(", ".join(rec["cloud_providers"])),
        )
    console.print(table)

    while True:
        choice = Prompt.ask(
            "Enter a number to see details (or press Enter to go back)", default="", show_default=False
        )
        if not choice:
            return
        if not choice.isdigit() or not 1 <= int(choice) <= len(recs):
            console.print(f"[red]Please enter a number between 1 and {len(recs)}.[/]")
            continue
        rec = recs[int(choice) - 1]
        steps = "\n".join(f"  {n}. {escape(step)}" for n, step in enumerate(rec["steps"], start=1))
        console.print(Panel(
            f"{escape(rec['description'])}\n\n"
            f"[bold]Service:[/] {escape(rec['service'])}   "
            f"[bold]Type:[/] {rec['recommendation_type'].replace('_', ' ')}\n"
            f"[bold]Current cost:[/] {_inr(rec['current_cost'])} / month   "
            f"[bold]Potential savings:[/] [green]{_inr(rec['potential_savings'])}[/] / month\n"
            f"[bold]Effort:[/] {rec['implementation_effort']}   [bold]Risk:[/] {rec['risk_level']}   "
            f"[bold]Providers:[/] {escape(', '.join(rec['cloud_providers']))}\n\n"
            f"[bold]Steps[/]\n{steps}",
            title=escape(rec["title"]),
            border_style="green",
        ))


# --------------------------------------------------------------------------- #
# Menu actions
# --------------------------------------------------------------------------- #

def read_description() -> str:
    """Read a multi-line description, or load it from a file with ``@path``."""
    console.print(
        "Type or paste the project description. Press [bold]Enter on an empty line[/] to finish.\n"
        "[dim]Tip: type @path\\to\\file.txt to load the description from a file.[/]"
    )
    lines: list[str] = []
    while True:
        line = input("> " if not lines else "  ")
        if not lines and line.strip().startswith("@"):
            path = Path(line.strip()[1:].strip().strip('"')).expanduser()
            if not path.is_file():
                raise CostOptimizerError(f"File not found: {path}")
            return path.read_text(encoding="utf-8")
        if not line.strip():
            if lines:
                return "\n".join(lines)
            continue
        lines.append(line)


def action_new_description(pipeline: CostOptimizerPipeline) -> None:
    description = read_description()
    pipeline.save_description(description)
    console.print(f"[green]Saved[/] {pipeline.workspace.description}")
    profile = pipeline.extract_profile()
    console.print(f"[green]Saved[/] {pipeline.workspace.profile}")
    show_profile(profile)


def action_run_pipeline(pipeline: CostOptimizerPipeline) -> None:
    report = pipeline.run_all()
    console.print(f"[green]Saved[/] {pipeline.workspace.billing}")
    console.print(f"[green]Saved[/] {pipeline.workspace.report}")
    show_summary(report)


def action_view_recommendations(pipeline: CostOptimizerPipeline) -> None:
    show_recommendations(pipeline.load_report())


def action_view_summary(pipeline: CostOptimizerPipeline) -> None:
    show_summary(pipeline.load_report())


def action_export(pipeline: CostOptimizerPipeline, formats: tuple[str, ...] | None = None) -> None:
    report = pipeline.load_report()
    if formats is None:
        choice = Prompt.ask("Export format: [1] JSON  [2] HTML  [3] Both", choices=["1", "2", "3"], default="3")
        formats = {"1": ("json",), "2": ("html",), "3": ("json", "html")}[choice]

    # Profile and billing enrich the HTML report but are optional.
    profile = pipeline.load_profile() if pipeline.workspace.profile.is_file() else None
    billing = pipeline.load_billing() if pipeline.workspace.billing.is_file() else None
    for path in export_report(report, pipeline.workspace.exports, formats, profile=profile, billing=billing):
        console.print(f"[green]Exported[/] {path}")


ACTIONS = {
    "1": action_new_description,
    "2": action_run_pipeline,
    "3": action_view_recommendations,
    "4": action_export,
    "5": action_view_summary,
}


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #

def _report_error(exc: CostOptimizerError, log_path: Path) -> None:
    console.print(f"[bold red]Error:[/] {escape(str(exc))}")
    if isinstance(exc, LLMResponseError):
        console.print(f"[dim]The raw LLM responses are in {log_path}.[/]")


def setup_logging(output_dir: Path, verbose: bool) -> Path:
    """Log everything (including raw LLM replies) to a file; warnings to the console."""
    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / LOG_FILE
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    console_handler = RichHandler(console=console, show_time=False, show_path=False)
    console_handler.setLevel(logging.INFO if verbose else logging.WARNING)

    root = logging.getLogger("cloud_optimizer")
    root.setLevel(logging.DEBUG)
    root.handlers[:] = [file_handler, console_handler]
    return log_path


def run_menu(pipeline: CostOptimizerPipeline, log_path: Path) -> None:
    console.print(Panel.fit(
        "[bold]AI-Powered Cloud Cost Optimizer[/]\n"
        f"[dim]Model: {escape(pipeline.settings.model)}  |  Output: {pipeline.settings.output_dir}[/]",
        border_style="cyan",
    ))
    while True:
        console.print()
        for key, label in MENU:
            console.print(f"  [cyan]{key}[/]. {label}")
        choice = Prompt.ask("Select an option", choices=[key for key, _ in MENU], show_choices=False)
        if choice == "0":
            console.print("Goodbye!")
            return
        try:
            ACTIONS[choice](pipeline)
        except CostOptimizerError as exc:
            _report_error(exc, log_path)
        except KeyboardInterrupt:
            console.print("\n[yellow]Cancelled.[/]")


def run_headless(pipeline: CostOptimizerPipeline, description_file: Path) -> None:
    if not description_file.is_file():
        raise CostOptimizerError(f"Description file not found: {description_file}")
    pipeline.save_description(description_file.read_text(encoding="utf-8"))
    show_profile(pipeline.extract_profile())
    action_run_pipeline(pipeline)
    action_export(pipeline, formats=("json", "html"))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="cost_optimizer.py",
        description="LLM-driven cloud cost optimizer: profile -> synthetic billing -> recommendations.",
    )
    parser.add_argument(
        "--run", metavar="DESCRIPTION_FILE", type=Path,
        help="run the full pipeline non-interactively for this description file, then export",
    )
    parser.add_argument(
        "--output-dir", type=Path,
        help="folder for generated artifacts (default: ./data or OUTPUT_DIR from .env)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="show progress logs")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        settings = Settings.from_env(output_dir=args.output_dir)
    except CostOptimizerError as exc:
        console.print(f"[bold red]Configuration error:[/] {escape(str(exc))}")
        return 2

    log_path = setup_logging(settings.output_dir, args.verbose)
    pipeline = CostOptimizerPipeline(
        settings,
        client_factory=lambda: create_llm_client(settings),
        progress=lambda message: console.print(f"[cyan]>[/] {message}"),
    )

    try:
        if args.run:
            run_headless(pipeline, args.run)
        else:
            run_menu(pipeline, log_path)
    except CostOptimizerError as exc:
        _report_error(exc, log_path)
        return 1
    except (KeyboardInterrupt, EOFError):
        console.print("\nExiting.")
        return 130
    return 0
