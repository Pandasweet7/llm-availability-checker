#!/usr/bin/env python3
"""LLM Availability Checker — CLI interface."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich.table import Table

from checker.config import load_config
from checker.models import CheckStatus, ModelInfo, TestResult
from checker.scanner import scan_all_providers
from checker.tester import test_all_models

console = Console()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check availability of LLM models across multiple providers"
    )
    parser.add_argument(
        "-c", "--config",
        type=Path,
        default=None,
        help="Path to config.yaml (default: config.yaml in project root)",
    )
    parser.add_argument(
        "--skip-test",
        action="store_true",
        help="Only scan for models, skip availability testing",
    )
    parser.add_argument(
        "--copy",
        action="store_true",
        help="Print all model names (one per line) for easy copying",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results as JSON",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=10,
        help="Max concurrent requests for testing (default: 10)",
    )
    parser.add_argument(
        "--select",
        action="store_true",
        help="Interactively select which models to test after scanning",
    )
    return parser.parse_args()


async def run_scan(providers) -> list[ModelInfo]:
    """Phase 1: Scan all providers to discover models."""
    console.print()
    console.print(
        Panel("[bold cyan]STEP 1: Scanning Providers[/bold cyan]", expand=False)
    )
    console.print()

    results: list[ModelInfo] = []
    scan_progress = {}

    def on_scan(provider_name: str, count: int | None, error: str | None):
        if count is not None:
            scan_progress[provider_name] = f"[green]{count} models found[/green]"
        else:
            scan_progress[provider_name] = f"[red]Error: {error}[/red]"

    with console.status("[bold blue]Scanning providers...", spinner="dots"):
        results = await scan_all_providers(providers, callback=on_scan)

    for name, status in scan_progress.items():
        console.print(f"  {name:<20} {status}")

    console.print()
    console.print(f"  [bold]Total: {len(results)} models discovered[/bold]")
    console.print()

    return results


def select_models_interactive(models: list[ModelInfo]) -> list[ModelInfo]:
    """Let user interactively select which models to test."""
    # Group by provider
    grouped: dict[str, list[ModelInfo]] = {}
    for m in models:
        grouped.setdefault(m.provider_name, []).append(m)

    # Build numbered list
    entries: list[tuple[int, str, ModelInfo]] = []
    idx = 1
    for provider in sorted(grouped.keys()):
        for m in sorted(grouped[provider], key=lambda x: x.model_id):
            entries.append((idx, provider, m))
            idx += 1

    # Show the list
    table = Table(show_header=True, header_style="bold white", show_lines=False)
    table.add_column("#", style="dim", justify="right", max_width=5)
    table.add_column("Provider", style="cyan", min_width=12)
    table.add_column("Model", style="white", min_width=30)

    for num, provider, m in entries:
        table.add_row(str(num), provider, m.model_id)

    console.print(table)
    console.print()
    console.print("[dim]Enter model numbers to test, separated by commas.[/dim]")
    console.print("[dim]Examples:  1,3,5  or  1-10  or  all[/dim]")
    console.print()

    selection = console.input("[bold cyan]Select models: [/bold cyan]").strip().lower()

    if selection == "all":
        return models

    selected_indices: set[int] = set()
    for part in selection.split(","):
        part = part.strip()
        if "-" in part:
            try:
                start, end = part.split("-", 1)
                for i in range(int(start), int(end) + 1):
                    selected_indices.add(i)
            except ValueError:
                continue
        else:
            try:
                selected_indices.add(int(part))
            except ValueError:
                continue

    selected = []
    for num, provider, m in entries:
        if num in selected_indices:
            selected.append(m)

    if not selected:
        console.print("[yellow]No valid models selected. Testing all.[/yellow]")
        return models

    console.print(f"\n[green]Selected {len(selected)} models to test.[/green]\n")
    return selected


async def run_test(
    models: list[ModelInfo],
    providers,
    concurrency: int = 10,
) -> list[TestResult]:
    """Phase 2: Test each model's availability."""
    total = len(models)
    console.print(
        Panel(
            f"[bold cyan]STEP 2: Testing Availability ({total} models)[/bold cyan]",
            expand=False,
        )
    )
    console.print()

    tested = 0
    progress = Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    )
    task = progress.add_task("Testing...", total=total)

    def on_test(result: TestResult):
        nonlocal tested
        tested += 1
        progress.update(task, advance=1)

    with progress:
        results = await test_all_models(
            models, providers, callback=on_test, concurrency=concurrency
        )

    return results


def print_results_table(results: list[TestResult]):
    """Print a rich table of test results."""
    console.print()

    table = Table(show_header=True, header_style="bold white", show_lines=True)
    table.add_column("Provider", style="cyan", min_width=12)
    table.add_column("Model", style="white", min_width=30)
    table.add_column("Status", min_width=12)
    table.add_column("Latency", justify="right", min_width=8)
    table.add_column("Error", style="dim", max_width=40)

    # Sort: available first, then by latency (lowest first)
    for r in sorted(results, key=lambda x: (
        0 if x.status == CheckStatus.AVAILABLE else 1,
        x.latency_ms if x.latency_ms > 0 else 999999,
        x.provider_name,
        x.model_id,
    )):
        if r.status == CheckStatus.AVAILABLE:
            status_str = "[green]Available[/green]"
        elif r.status == CheckStatus.UNAVAILABLE:
            status_str = "[red]Unavailable[/red]"
        else:
            status_str = "[yellow]Error[/yellow]"

        latency_str = f"{r.latency_ms}ms" if r.latency_ms > 0 else "-"
        error_str = r.error_message[:60] if r.error_message else ""

        table.add_row(r.provider_name, r.model_id, status_str, latency_str, error_str)

    console.print(table)

    # Summary
    avail = sum(1 for r in results if r.status == CheckStatus.AVAILABLE)
    unavail = sum(1 for r in results if r.status == CheckStatus.UNAVAILABLE)
    errors = sum(1 for r in results if r.status == CheckStatus.ERROR)

    console.print()
    console.print(
        f"  [green]Available: {avail}[/green]  "
        f"[red]Unavailable: {unavail}[/red]  "
        f"[yellow]Errors: {errors}[/yellow]"
    )
    console.print()


def print_copy_list(results: list[TestResult]):
    """Print model names for easy copying."""
    console.print()
    console.print("[bold]── All model names ──[/bold]")
    console.print()
    for r in sorted(results, key=lambda x: (
        0 if x.status == CheckStatus.AVAILABLE else 1,
        x.latency_ms if x.latency_ms > 0 else 999999,
        x.provider_name,
        x.model_id,
    )):
        print(f"{r.provider_name}/{r.model_id}")
    console.print()
    console.print("[bold]── Available models only ──[/bold]")
    console.print()
    for r in sorted(results, key=lambda x: (x.latency_ms, x.provider_name, x.model_id)):
        if r.status == CheckStatus.AVAILABLE:
            print(f"{r.provider_name}/{r.model_id}")


def output_json(results: list[TestResult]):
    """Print results as JSON."""
    data = [
        {
            "provider": r.provider_name,
            "model": r.model_id,
            "status": r.status.value,
            "latency_ms": r.latency_ms,
            "error": r.error_message or None,
            "status_code": r.status_code or None,
        }
        for r in results
    ]
    print(json.dumps(data, indent=2))


async def main():
    args = parse_args()

    try:
        providers = load_config(args.config)
    except FileNotFoundError as e:
        console.print(f"[red]Error: {e}[/red]")
        sys.exit(1)

    if not providers:
        console.print("[red]No providers configured in config.yaml[/red]")
        sys.exit(1)

    console.print(
        Panel(
            f"[bold]LLM Availability Checker[/bold]\n"
            f"Providers: {', '.join(p.name for p in providers)}",
            expand=False,
        )
    )

    # Phase 1: Scan
    models = await run_scan(providers)

    if not models:
        console.print("[yellow]No models discovered. Check your API keys and config.[/yellow]")
        sys.exit(1)

    if args.skip_test:
        if args.json:
            data = [
                {"provider": m.provider_name, "model": m.model_id}
                for m in models
            ]
            print(json.dumps(data, indent=2))
        elif args.copy:
            for m in sorted(models, key=lambda x: (x.provider_name, x.model_id)):
                print(f"{m.provider_name}/{m.model_id}")
        else:
            console.print("[dim]Skipping availability test (--skip-test)[/dim]")
        return

    # Interactive model selection
    if args.select:
        models = select_models_interactive(models)

    # Phase 2: Test
    results = await run_test(models, providers, concurrency=args.concurrency)

    # Output
    if args.json:
        output_json(results)
    elif args.copy:
        print_copy_list(results)
    else:
        print_results_table(results)
        print_copy_list(results)


if __name__ == "__main__":
    asyncio.run(main())
