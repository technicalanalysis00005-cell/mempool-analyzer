"""Rich terminal display for mempool analysis."""

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.layout import Layout
from rich.text import Text
from rich.live import Live
from rich import box
import time

from .analyzer import (
    PendingTx, MEVSignal, LargeTransfer,
    AnalyzerStats, GasStats
)

console = Console()


def format_addr(addr: str, length: int = 8) -> str:
    if not addr or len(addr) < length:
        return addr or "N/A"
    return f"{addr[:6]}...{addr[-4:]}"


def format_eth(val: float) -> str:
    if val >= 1000:
        return f"{val:,.1f}"
    elif val >= 1:
        return f"{val:.4f}"
    elif val > 0:
        return f"{val:.6f}"
    return "0"


def severity_style(severity: str) -> str:
    return {
        "high": "bold red",
        "medium": "bold yellow",
        "low": "dim cyan",
    }.get(severity, "white")


def render_tx_row(pt: PendingTx) -> Table:
    """Render a single transaction as a compact row."""
    style = {
        "dex_swap": "green",
        "mev_bot": "bold red",
        "contract_creation": "cyan",
        "contract_call": "yellow",
        "transfer": "white",
        "empty": "dim",
    }.get(pt.classification, "white")

    t = Table(show_header=False, box=None, padding=(0, 1))
    t.add_column(width=10)
    t.add_column(width=20)
    t.add_column(width=14)
    t.add_column(width=10)
    t.add_column(width=12)

    label = pt.classification
    if pt.router_name:
        label = pt.router_name.split(" ")[0]

    t.add_row(
        Text(format_addr(pt.hash, 10), style=style),
        Text(label, style=style),
        Text(f"{format_eth(pt.value_eth)} ETH", style="bold" if pt.value_eth > 10 else ""),
        Text(f"{pt.gas_price_gwei:.1f} gwei", style="red" if pt.gas_price_gwei > 100 else ""),
        Text(f"gas: {pt.gas_limit:,}", style="dim"),
    )
    return t


def render_gas_panel(gas: GasStats) -> Panel:
    """Render gas statistics panel."""
    t = Table(show_header=False, box=box.SIMPLE, padding=(0, 2))
    t.add_column("Metric", style="dim")
    t.add_column("Value", justify="right", style="bold")
    t.add_row("Samples", str(gas.count))
    t.add_row("Mean", f"{gas.mean:.2f} gwei")
    t.add_row("Median", f"{gas.median:.2f} gwei")
    t.add_row("P90", f"{gas.p90:.2f} gwei")
    t.add_row("Max", f"{gas.max_val:.2f} gwei")
    t.add_row("Min", f"{gas.min_val:.2f} gwei")
    return Panel(t, title="⛽ Gas Prices (5 min window)", border_style="blue")


def render_stats_panel(stats: AnalyzerStats) -> Panel:
    """Render overall stats panel."""
    t = Table(show_header=False, box=box.SIMPLE, padding=(0, 2))
    t.add_column("Metric", style="dim")
    t.add_column("Value", justify="right", style="bold")
    t.add_row("Duration", f"{stats.duration:.0f}s")
    t.add_row("Total TXs", str(stats.total_seen))
    t.add_row("TX/sec", f"{stats.total_seen / max(stats.duration, 1):.2f}")
    t.add_row("Total Value", f"{format_eth(stats.total_value_eth)} ETH")
    t.add_row("Large Transfers", str(len(stats.large_transfers)))
    t.add_row("MEV Signals", str(len(stats.mev_signals)))

    if stats.by_classification:
        t.add_row("", "")
        t.add_row("[bold]Classification[/bold]", "[bold]Count[/bold]")
        for cls, cnt in sorted(stats.by_classification.items(), key=lambda x: -x[1]):
            t.add_row(f"  {cls}", str(cnt))

    return Panel(t, title="📊 Session Stats", border_style="green")


def render_mev_panel(signals: list[MEVSignal]) -> Panel:
    """Render MEV signals panel."""
    if not signals:
        return Panel("[dim]No MEV signals detected yet...[/dim]", title="🚨 MEV Signals", border_style="red")

    t = Table(box=box.SIMPLE, padding=(0, 1))
    t.add_column("Time", style="dim", width=8)
    t.add_column("Type", width=10)
    t.add_column("Severity", width=10)
    t.add_column("Description", ratio=1)

    for sig in signals[-10:]:  # Last 10
        elapsed = f"{time.time() - sig.timestamp:.0f}s ago"
        t.add_row(
            elapsed,
            Text(sig.signal_type, style=severity_style(sig.severity)),
            Text(sig.severity.upper(), style=severity_style(sig.severity)),
            sig.description[:80],
        )

    return Panel(t, title="🚨 MEV Signals", border_style="red")


def render_large_transfers_panel(transfers: list[LargeTransfer]) -> Panel:
    """Render large transfers panel."""
    if not transfers:
        return Panel("[dim]No large transfers detected...[/dim]", title="💰 Large Transfers", border_style="yellow")

    t = Table(box=box.SIMPLE, padding=(0, 1))
    t.add_column("Time", style="dim", width=8)
    t.add_column("From", width=14)
    t.add_column("To", width=14)
    t.add_column("Value", justify="right", width=14)

    for lt in transfers[-10:]:
        elapsed = f"{time.time() - lt.timestamp:.0f}s ago"
        t.add_row(
            elapsed,
            format_addr(lt.from_addr),
            format_addr(lt.to_addr),
            f"{format_eth(lt.value_eth)} ETH",
        )

    return Panel(t, title="💰 Large Transfers (≥10 ETH)", border_style="yellow")


def render_block_analysis(data: dict) -> None:
    """Render block analysis results (non-live mode)."""
    console.print()
    console.rule("[bold blue]Ethereum Recent Block Analysis[/bold blue]")
    console.print(f"  Latest block: [bold]{data['latest_block']}[/bold]")
    console.print(f"  Blocks analyzed: [bold]{len(data['blocks'])}[/bold]")
    console.print(f"  Total transactions: [bold]{data['total_txs']}[/bold]")
    console.print(f"  Avg gas utilization: [bold]{data['avg_gas_utilization']}%[/bold]")
    console.print()

    # Gas stats
    gs = data.get("gas_price_stats", {})
    if gs:
        t = Table(title="⛽ Gas Price Stats", box=box.ROUNDED)
        t.add_column("Metric", style="dim")
        t.add_column("Value", justify="right")
        for k, v in gs.items():
            label = k.replace("_", " ").title()
            suffix = " gwei" if "gwei" in k else ""
            t.add_row(label, f"{v}{suffix}")
        console.print(t)
        console.print()

    # Blocks
    if data["blocks"]:
        t = Table(title="📦 Blocks", box=box.ROUNDED)
        t.add_column("Block", justify="right")
        t.add_column("TXs", justify="right")
        t.add_column("Util %", justify="right")
        t.add_column("Base Fee", justify="right")
        for b in data["blocks"]:
            util_color = "green" if b["utilization_pct"] < 80 else "yellow" if b["utilization_pct"] < 95 else "red"
            t.add_row(
                str(b["number"]),
                str(b["tx_count"]),
                Text(f"{b['utilization_pct']}%", style=util_color),
                f"{b['base_fee_gwei']} gwei",
            )
        console.print(t)
        console.print()

    # Large transfers
    if data["large_transfers"]:
        t = Table(title="💰 Large Transfers", box=box.ROUNDED)
        t.add_column("Block", justify="right")
        t.add_column("From", width=14)
        t.add_column("To", width=14)
        t.add_column("Value (ETH)", justify="right")
        t.add_column("Gas Price", justify="right")
        for tx in data["large_transfers"][:15]:
            t.add_row(
                str(tx["block"]),
                format_addr(tx["from"]),
                format_addr(tx["to"] or "contract"),
                f"{format_eth(tx['value_eth'])}",
                f"{tx['gas_price_gwei']} gwei",
            )
        console.print(t)
        console.print()

    # DEX swaps
    if data["dex_swaps"]:
        t = Table(title="🔄 DEX Swaps", box=box.ROUNDED)
        t.add_column("Block", justify="right")
        t.add_column("Router")
        t.add_column("Value (ETH)", justify="right")
        for tx in data["dex_swaps"][:15]:
            t.add_row(
                str(tx["block"]),
                tx["router"],
                f"{format_eth(tx['value_eth'])}",
            )
        console.print(t)

    console.print()
