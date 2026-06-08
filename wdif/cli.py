from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from wdif.config import ConfigError, load_config
from wdif.core.runner import run_batch, run_staged_batch
from wdif.engine import DiagnosticEngine
from wdif.evidence import EvidenceBundle
from wdif.alignment import align_evidence
from wdif.evidence_diff import diff_evidence
from wdif.export import render_aggregate_html
from wdif.ingestion import DeadLetterQueue, TraceStagingBuffer, read_json_stream
from wdif.parser import OpenInferenceParser
from wdif.realtime import watch_file
from wdif.replay import EvidenceSnapshotEngine, ReplayEngine, diff_snapshots
from wdif.report import render_html_report, render_markdown_report

app = typer.Typer(help="Diagnose LLM, RAG, and agent failures from local trace JSON.")
console = Console()


@app.command()
def analyze(
    trace_file: Path = typer.Argument(..., exists=True, readable=True, help="JSON trace file to inspect."),
    config_file: Optional[Path] = typer.Option(None, "--config", "-c", exists=True, readable=True),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable diagnostics."),
    report: Optional[Path] = typer.Option(None, "--report", help="Write a Markdown or HTML report."),
    fail_on_critical: bool = typer.Option(False, help="Exit non-zero when a critical diagnostic is found."),
    policy_exit: bool = typer.Option(False, "--policy-exit", help="Use configured severity exit codes."),
):
    """Analyze an OpenInference/OpenTelemetry trace JSON file."""

    payload = json.loads(trace_file.read_text(encoding="utf-8"))
    roots = OpenInferenceParser().parse_file_payload(payload)
    config = _load_config_or_exit(config_file)
    diagnostics = DiagnosticEngine(config=config).analyze(roots)

    if report:
        _write_report(report, trace_file, roots, diagnostics)

    if json_output:
        console.print_json(data=[diagnostic.to_dict() for diagnostic in diagnostics])
    else:
        _render_human_report(trace_file, roots, diagnostics)

    if fail_on_critical and any(item.severity == "CRITICAL" for item in diagnostics):
        raise typer.Exit(2)
    if policy_exit:
        raise typer.Exit(config.exit_code_for({item.severity for item in diagnostics}))


@app.command()
def batch(
    trace_dir: Path = typer.Argument(..., exists=True, file_okay=False, readable=True),
    config_file: Optional[Path] = typer.Option(None, "--config", "-c", exists=True, readable=True),
    workers: Optional[int] = typer.Option(None, "--workers", "-w", min=1),
    staged: bool = typer.Option(False, "--staged", help="Group spans by trace_id across files before analysis."),
    dlq: Optional[Path] = typer.Option(None, "--dlq", help="Write malformed JSON lines to this file."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable summary."),
    fail_on_critical: bool = typer.Option(False, help="Exit non-zero when any file has a critical diagnostic."),
    policy_exit: bool = typer.Option(False, "--policy-exit", help="Use configured severity exit codes."),
):
    """Analyze every JSON trace in a directory."""

    config = _load_config_or_exit(config_file)
    trace_files = sorted(trace_dir.glob("*.json")) + sorted(trace_dir.glob("*.jsonl"))
    if staged:
        staged_result = run_staged_batch(trace_files, config_file, dlq_path=dlq)
        summary = [staged_result.__dict__]
    else:
        batch_result = run_batch(trace_files, config_file, workers=workers)
        summary = [result.__dict__ for result in batch_result.results]

    if json_output:
        console.print_json(data=summary)
    else:
        table = Table(show_header=True, header_style="bold")
        table.add_column("Trace")
        table.add_column("Diagnostics", justify="right")
        table.add_column("Critical", justify="right")
        for item in summary:
            table.add_row(
                item["trace_file"],
                str(item["diagnostic_count"]),
                str(item["critical_count"]),
            )
        console.print(table)

    if fail_on_critical and any(item["critical_count"] for item in summary):
        raise typer.Exit(2)
    if policy_exit:
        severities = {
            diagnostic["severity"]
            for item in summary
            for diagnostic in item["diagnostics"]
        }
        diagnostic_exit = config.exit_code_for(severities)
        ingestion_exit = max(config.ingestion_exit_code(item.get("dead_letter_count", 0)) for item in summary)
        raise typer.Exit(max(diagnostic_exit, ingestion_exit))


@app.command()
def stream(
    trace_file: Path = typer.Argument(..., exists=True, readable=True),
    config_file: Optional[Path] = typer.Option(None, "--config", "-c", exists=True, readable=True),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable diagnostics."),
    report: Optional[Path] = typer.Option(None, "--report", help="Write a Markdown or HTML report."),
    dlq: Optional[Path] = typer.Option(None, "--dlq", help="Write malformed JSON lines to this file."),
    policy_exit: bool = typer.Option(False, "--policy-exit", help="Use configured severity and ingestion exit codes."),
):
    """Stream JSON/JSONL trace payloads without loading the entire collection at once."""

    parser = OpenInferenceParser()
    config = _load_config_or_exit(config_file)
    engine = DiagnosticEngine(config=config)
    all_diagnostics = []
    all_roots = []
    dead_letter_count = 0

    staging = TraceStagingBuffer(
        max_traces=config.ingestion.max_active_traces,
        max_spans_per_trace=config.ingestion.max_trace_spans,
    )
    read_result = read_json_stream(trace_file, DeadLetterQueue(dlq) if dlq else None)
    dead_letter_count += len(read_result.dead_letters)
    staging.extend(read_result.payloads)

    payloads = staging.flush()
    for payload in payloads:
        roots = parser.parse_file_payload(payload)
        all_roots.extend(roots)
        all_diagnostics.extend(engine.analyze(roots))

    if report:
        _write_report(report, trace_file, all_roots, all_diagnostics)

    if json_output:
        console.print_json(
            data={
                "ingestion": {
                    "trace_payloads": len(payloads),
                    "spilled_trace_count": staging.spilled_trace_count,
                    "dead_letter_count": dead_letter_count,
                    "dlq_path": str(dlq) if dlq else None,
                },
                "diagnostics": [diagnostic.to_dict() for diagnostic in all_diagnostics],
            }
        )
    else:
        _render_human_report(
            trace_file,
            all_roots,
            all_diagnostics,
            payload_count=len(payloads),
            dead_letter_count=dead_letter_count,
        )

    if policy_exit:
        diagnostic_exit = config.exit_code_for({diagnostic.severity for diagnostic in all_diagnostics})
        ingestion_exit = config.ingestion_exit_code(dead_letter_count)
        raise typer.Exit(max(diagnostic_exit, ingestion_exit))


@app.command()
def watch(
    trace_file: Path = typer.Argument(..., help="JSONL file to tail for live telemetry."),
    config_file: Optional[Path] = typer.Option(None, "--config", "-c", exists=True, readable=True),
    dlq: Optional[Path] = typer.Option(None, "--dlq", help="Write malformed JSON lines to this file."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable watch summary on exit."),
    flush_after_seconds: float = typer.Option(2.0, "--flush-after", min=0.1),
    poll_interval_seconds: float = typer.Option(0.25, "--poll-interval", min=0.05),
    max_seconds: Optional[float] = typer.Option(None, "--max-seconds", min=0.1),
    start_at_end: bool = typer.Option(False, "--start-at-end", help="Only process lines appended after startup."),
    policy_exit: bool = typer.Option(False, "--policy-exit", help="Use configured severity and ingestion exit codes."),
):
    """Tail a JSONL file and analyze traces as spans arrive in near real time."""

    config = _load_config_or_exit(config_file)
    stats = watch_file(
        trace_file=trace_file,
        config_path=config_file,
        dlq_path=dlq,
        flush_after_seconds=flush_after_seconds,
        poll_interval_seconds=poll_interval_seconds,
        max_seconds=max_seconds,
        start_at_end=start_at_end,
    )

    if json_output:
        console.print_json(data=stats.to_dict())
    else:
        console.print(
            Panel(
                f"[bold]Lines read:[/bold] {stats.lines_read}\n"
                f"[bold]Spans seen:[/bold] {stats.spans_seen}\n"
                f"[bold]Traces flushed:[/bold] {stats.traces_flushed}\n"
                f"[bold]Traces evicted:[/bold] {stats.traces_evicted}\n"
                f"[bold]Dead letters:[/bold] {stats.dead_letter_count}\n"
                f"[bold]Diagnostics:[/bold] {len(stats.diagnostics)}",
                title="WhyDidItFail Watch",
                border_style="cyan",
            )
        )
        if stats.diagnostics:
            table = Table(show_header=True, header_style="bold")
            table.add_column("Severity")
            table.add_column("Failure")
            table.add_column("Trace")
            table.add_column("Span")
            table.add_column("Diagnosis")
            for diagnostic in stats.diagnostics:
                style = "red" if diagnostic.severity == "CRITICAL" else "yellow"
                table.add_row(
                    f"[{style}]{diagnostic.severity}[/{style}]",
                    diagnostic.failure_type.value,
                    diagnostic.trace_id or "",
                    diagnostic.target_span_id,
                    diagnostic.message,
                )
            console.print(table)

    if policy_exit:
        diagnostic_exit = config.exit_code_for({diagnostic.severity for diagnostic in stats.diagnostics})
        ingestion_exit = config.ingestion_exit_code(stats.dead_letter_count)
        raise typer.Exit(max(diagnostic_exit, ingestion_exit))


@app.command()
def snapshot(
    trace_file: Path = typer.Argument(..., exists=True, readable=True, help="Trace JSON/JSONL file to snapshot."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Output .wdif snapshot path."),
    config_file: Optional[Path] = typer.Option(None, "--config", "-c", exists=True, readable=True),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable snapshot metadata."),
):
    """Capture an immutable replay snapshot for deterministic RCA verification."""

    config = _load_config_or_exit(config_file)
    snapshot_path = output or trace_file.with_suffix(".wdif")
    evidence = EvidenceSnapshotEngine().capture_trace_file(trace_file, config=config)
    EvidenceSnapshotEngine.save_snapshot(evidence, snapshot_path)
    payload = {
        "snapshot_path": str(snapshot_path),
        "snapshot_id": evidence.snapshot_id,
        "snapshot_hash": evidence.snapshot_hash,
        "diagnostic_count": len(evidence.diagnostics),
        "span_count": evidence.metadata.get("span_count", 0),
    }
    if json_output:
        console.print_json(data=payload)
    else:
        console.print(
            Panel(
                f"[bold]Snapshot:[/bold] {snapshot_path}\n"
                f"[bold]Snapshot ID:[/bold] {evidence.snapshot_id}\n"
                f"[bold]SHA256:[/bold] {evidence.snapshot_hash}\n"
                f"[bold]Diagnostics:[/bold] {len(evidence.diagnostics)}",
                title="WDIF Snapshot",
                border_style="cyan",
            )
        )


@app.command()
def replay(
    snapshot_file: Path = typer.Argument(..., exists=True, readable=True, help="Replay .wdif snapshot file."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable replay result."),
):
    """Replay an evidence snapshot and verify deterministic diagnostic equality."""

    evidence = EvidenceSnapshotEngine.load_snapshot(snapshot_file)
    result = ReplayEngine().replay(evidence)
    if json_output:
        console.print_json(data=result.to_dict())
    else:
        status = "MATCH" if result.matches_original else "DRIFT"
        color = "green" if result.matches_original else "red"
        console.print(
            Panel(
                f"[bold]Snapshot ID:[/bold] {result.snapshot_id}\n"
                f"[bold]Hash valid:[/bold] {result.snapshot_hash_valid}\n"
                f"[bold]Manifest valid:[/bold] {result.determinism_manifest_valid}\n"
                f"[bold]Replay status:[/bold] [{color}]{status}[/{color}]\n"
                f"[bold]Diff count:[/bold] {result.diagnostic_diff['changed_count']}",
                title="WDIF Replay",
                border_style=color,
            )
        )
    if not result.matches_original:
        raise typer.Exit(1)


@app.command()
def align(
    baseline: Path = typer.Argument(..., exists=True, readable=True, help="Baseline .wdif snapshot."),
    candidate: Path = typer.Argument(..., exists=True, readable=True, help="Candidate .wdif snapshot."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable alignment."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Write canonical alignment JSON."),
):
    """Semantically align operations across two .wdif snapshots."""

    result = align_evidence(
        _evidence_bundle_from_snapshot(baseline),
        _evidence_bundle_from_snapshot(candidate),
    )
    payload = result.canonical_dict()
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(result.canonical_bytes())
    if json_output:
        console.print_json(data=payload)
        return
    _render_summary_panel("WDIF Semantic Alignment", payload["summary"])


@app.command("diff")
def diff_command(
    before: Path = typer.Argument(..., exists=True, readable=True, help="Earlier .wdif snapshot."),
    after: Path = typer.Argument(..., exists=True, readable=True, help="Later .wdif snapshot."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable diff."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Write canonical EvidenceDiff JSON."),
    evidence: bool = typer.Option(False, "--evidence", help="Use the EvidenceDiff v1 structural comparison."),
):
    """Diff two snapshots using the stable v0.1 diagnostic contract."""

    before_snapshot = EvidenceSnapshotEngine.load_snapshot(before)
    after_snapshot = EvidenceSnapshotEngine.load_snapshot(after)
    if not evidence:
        result = diff_snapshots(before_snapshot, after_snapshot)
        if json_output:
            console.print_json(data=result)
            return
        console.print(
            Panel(
                f"[bold]Trace IDs match:[/bold] {result['trace_id_matches']}\n"
                f"[bold]Before hash valid:[/bold] {result['snapshot_a_hash_valid']}\n"
                f"[bold]After hash valid:[/bold] {result['snapshot_b_hash_valid']}\n"
                f"[bold]Before manifest valid:[/bold] {result['snapshot_a_manifest_valid']}\n"
                f"[bold]After manifest valid:[/bold] {result['snapshot_b_manifest_valid']}\n"
                f"[bold]Diagnostic changes:[/bold] {result['diagnostic_diff']['changed_count']}\n"
                f"[bold]Propagation depth delta:[/bold] {result['propagation_depth']['delta']}",
                title="WDIF Snapshot Diff",
                border_style="cyan",
            )
        )
        return

    structural = diff_evidence(
        _evidence_bundle_from_snapshot(before),
        _evidence_bundle_from_snapshot(after),
        baseline_diagnostics=before_snapshot.diagnostics,
        candidate_diagnostics=after_snapshot.diagnostics,
    )
    payload = structural.canonical_dict()
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(structural.canonical_bytes())
    if json_output:
        console.print_json(data=payload)
        return
    _render_summary_panel("WDIF EvidenceDiff", payload["summary"])


@app.command()
def export(
    trace_dir: Path = typer.Argument(..., exists=True, file_okay=False, readable=True),
    output: Path = typer.Option(Path("wdif_export.html"), "--output", "-o"),
    config_file: Optional[Path] = typer.Option(None, "--config", "-c", exists=True, readable=True),
    workers: Optional[int] = typer.Option(None, "--workers", "-w", min=1),
    format: str = typer.Option("html", "--format"),
):
    """Export aggregate offline telemetry analytics."""

    if format.lower() != "html":
        raise typer.BadParameter("Only html export is currently supported.")

    trace_files = sorted(trace_dir.glob("*.json")) + sorted(trace_dir.glob("*.jsonl"))
    batch_result = run_batch(trace_files, config_file, workers=workers)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_aggregate_html(batch_result.results), encoding="utf-8")
    console.print(f"[green]Exported aggregate report to {output}[/green]")


@app.command()
def tree(trace_file: Path = typer.Argument(..., exists=True, readable=True)):
    """Print the reconstructed execution tree."""

    roots = _load_roots(trace_file)
    for root in roots:
        _print_span(root)


def _render_human_report(
    trace_file: Path,
    roots,
    diagnostics,
    payload_count: int | None = None,
    dead_letter_count: int = 0,
) -> None:
    span_count = sum(len(root.walk()) for root in roots)
    payload_line = f"[bold]Trace payloads:[/bold] {payload_count}\n" if payload_count is not None else ""
    dlq_line = f"[bold]Dead letters:[/bold] {dead_letter_count}\n" if dead_letter_count else ""
    console.print(
        Panel(
            f"[bold]Trace:[/bold] {trace_file}\n"
            f"{payload_line}"
            f"{dlq_line}"
            f"[bold]Root spans:[/bold] {len(roots)}\n"
            f"[bold]Total spans:[/bold] {span_count}\n"
            f"[bold]Diagnostics:[/bold] {len(diagnostics)}",
            title="WhyDidItFail",
            border_style="cyan",
        )
    )

    if not diagnostics:
        console.print("[green]No deterministic failure signatures detected.[/green]")
        return

    table = Table(show_header=True, header_style="bold")
    table.add_column("Severity")
    table.add_column("Failure")
    table.add_column("Span")
    table.add_column("Diagnosis")
    table.add_column("Suggested Fix")

    for diagnostic in diagnostics:
        style = "red" if diagnostic.severity == "CRITICAL" else "yellow"
        table.add_row(
            f"[{style}]{diagnostic.severity}[/{style}]",
            diagnostic.failure_type.value,
            diagnostic.target_span_id,
            diagnostic.message,
            diagnostic.suggested_fix,
        )

    console.print(table)


def _write_report(report: Path, trace_file: Path, roots, diagnostics) -> None:
    if report.suffix.lower() in {".html", ".htm"}:
        content = render_html_report(trace_file, roots, diagnostics)
    else:
        content = render_markdown_report(trace_file, roots, diagnostics)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(content, encoding="utf-8")


def _load_roots(trace_file: Path):
    parser = OpenInferenceParser()
    if trace_file.suffix.lower() == ".jsonl":
        roots = []
        for payload in parser.iter_trace_payloads(trace_file):
            roots.extend(parser.parse_file_payload(payload))
        return roots

    payload = json.loads(trace_file.read_text(encoding="utf-8"))
    return parser.parse_file_payload(payload)


def _load_config_or_exit(config_file: Optional[Path]):
    try:
        return load_config(config_file)
    except ConfigError as exc:
        console.print(f"[red]Invalid wdif config:[/red] {exc}")
        raise typer.Exit(64) from exc


def _evidence_bundle_from_snapshot(snapshot_file: Path) -> EvidenceBundle:
    snapshot = EvidenceSnapshotEngine.load_snapshot(snapshot_file)
    embedded = snapshot.metadata.get("evidence_bundle_v2")
    if isinstance(embedded, dict):
        return EvidenceBundle.from_canonical_dict(embedded)
    return EvidenceBundle.from_trace_roots(snapshot.deserialize_roots())


def _render_summary_panel(title: str, summary: dict[str, int]) -> None:
    console.print(
        Panel(
            "\n".join(
                f"[bold]{key}:[/bold] {summary[key]}"
                for key in sorted(summary)
            ),
            title=title,
            border_style="cyan",
        )
    )


def _print_span(span, indent: int = 0) -> None:
    prefix = "  " * indent
    console.print(
        f"{prefix}[bold]{span.name}[/bold] "
        f"({span.span_type.value}, id={span.span_id}, latency={span.latency_ms}ms)"
    )
    for child in span.children:
        _print_span(child, indent + 1)


def main(argv: Optional[list[str]] = None) -> None:
    app(args=argv)


if __name__ == "__main__":
    app()
