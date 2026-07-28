"""CLI interface for Mempool Analyzer."""

import asyncio
import time
import sys

import click
from rich.console import Console
from rich.live import Live
from rich.table import Table
from rich.panel import Panel
from rich import box

from .config import ETH_HTTP_RPC, ETH_WS_RPC, LARGE_VALUE_ETH
from .rpc import EthRPC, MempoolSubscriber, RPCError
from .analyzer import MempoolAnalyzer, analyze_recent_blocks, PendingTx
from .display import (
    console, render_gas_panel, render_stats_panel,
    render_mev_panel, render_large_transfers_panel,
    render_block_analysis, format_addr, format_eth,
)

CONTEXT_SETTINGS = {"help_option_names": ["-h", "--help"]}


@click.group(context_settings=CONTEXT_SETTINGS)
@click.version_option(version="0.1.0", prog_name="mempool-analyzer")
def cli():
    """Ethereum Mempool Analyzer — real-time tx monitoring and MEV detection."""
    pass


@cli.command()
@click.option("--blocks", "-n", default=5, help="Number of recent blocks to analyze")
@click.option("--rpc", default=ETH_HTTP_RPC, help="Ethereum HTTP RPC endpoint")
def blocks(blocks: int, rpc: str):
    """Analyze recent blocks for gas, large transfers, and DEX activity."""
    console.print(f"[dim]Connecting to {rpc}...[/dim]")
    try:
        client = EthRPC(rpc)
        with console.status("[bold green]Fetching blocks..."):
            data = analyze_recent_blocks(client, num_blocks=blocks)
        render_block_analysis(data)
    except Exception as e:
        console.print(f"[bold red]Error:[/red] {e}")
        sys.exit(1)


@cli.command()
@click.option("--duration", "-d", default=60, help="Monitor duration in seconds")
@click.option("--ws", default=ETH_WS_RPC, help="Ethereum WebSocket RPC endpoint")
@click.option("--rpc", default=ETH_HTTP_RPC, help="Ethereum HTTP RPC endpoint")
@click.option("--min-value", default=LARGE_VALUE_ETH, help="Min ETH value to flag as large transfer")
def live(duration: int, ws: str, rpc: str, min_value: float):
    """Live mempool monitoring via WebSocket subscription."""
    global LARGE_VALUE_ETH
    LARGE_VALUE_ETH = min_value

    console.print(f"[dim]Connecting to {rpc} (HTTP) and {ws} (WS)...[/dim]")

    eth_rpc = EthRPC(rpc)
    subscriber = MempoolSubscriber(ws)
    analyzer = MempoolAnalyzer(eth_rpc)

    console.print(f"[bold green]Monitoring mempool for {duration}s...[/bold green]")
    console.print(f"[dim]Large transfer threshold: {min_value} ETH[/dim]")
    console.print()

    async def process_tx(tx_hash: str):
        """Fetch and analyze each pending tx."""
        try:
            tx = eth_rpc.get_transaction(tx_hash)
            if tx:
                pt = analyzer.classify_tx(tx)
                signals = analyzer.analyze_tx(pt)
                # Signals are tracked in analyzer.stats
        except Exception:
            pass  # Tx may have already been mined or dropped

    async def run_monitor():
        from rich.layout import Layout

        def build_display():
            layout = Layout()
            layout.split_column(
                Layout(name="top", size=3),
                Layout(name="middle"),
                Layout(name="bottom"),
            )
            layout["top"].split_row(
                Layout(render_stats_panel(analyzer.stats)),
                Layout(render_gas_panel(analyzer.stats.gas_stats)),
            )
            layout["middle"].update(render_mev_panel(analyzer.stats.mev_signals))
            layout["bottom"].update(render_large_transfers_panel(analyzer.stats.large_transfers))
            return layout

        # Use a simple refresh approach with live display
        last_update = time.time()

        async def tx_callback(tx_hash):
            await process_tx(tx_hash)

        # Start a background task to refresh display
        async def refresh_loop():
            nonlocal last_update
            while True:
                await asyncio.sleep(2)
                analyzer.prune_old()
                last_update = time.time()

        refresh_task = asyncio.create_task(refresh_loop())

        try:
            with Live(build_display(), refresh_per_second=0.5, console=console) as live_display:
                async def update_display():
                    while True:
                        await asyncio.sleep(1)
                        live_display.update(build_display())

                display_task = asyncio.create_task(update_display())

                try:
                    await subscriber.subscribe_pending(tx_callback, duration_sec=duration)
                except RPCError as e:
                    console.print(f"\n[bold red]WebSocket Error:[/bold red] {e}")
                    console.print("[yellow]Falling back to polling mode...[/yellow]")
                    # Fallback: poll recent blocks
                    await _poll_fallback(eth_rpc, analyzer, duration)
                finally:
                    display_task.cancel()
                    refresh_task.cancel()
                    try:
                        await display_task
                    except asyncio.CancelledError:
                        pass
                    try:
                        await refresh_task
                    except asyncio.CancelledError:
                        pass
        except KeyboardInterrupt:
            pass

    try:
        asyncio.run(run_monitor())
    except KeyboardInterrupt:
        pass

    # Print final summary
    console.print()
    summary = analyzer.get_summary()
    console.rule("[bold blue]Session Summary[/bold blue]")
    t = Table(box=box.SIMPLE)
    t.add_column("Metric", style="dim")
    t.add_column("Value", justify="right")
    for k, v in summary.items():
        if isinstance(v, dict):
            for sk, sv in v.items():
                t.add_row(f"  {sk}", str(sv))
        else:
            t.add_row(k, str(v))
    console.print(t)


async def _poll_fallback(rpc: EthRPC, analyzer: MempoolAnalyzer, duration: int):
    """Fallback: poll latest block for new txs when WS unavailable."""
    seen_hashes = set()
    start = time.time()
    last_block = rpc.get_block_number()

    while time.time() - start < duration:
        try:
            current_block = rpc.get_block_number()
            if current_block > last_block:
                block = rpc.get_block(current_block, full_tx=True)
                if block:
                    for tx in block.get("transactions", []):
                        if isinstance(tx, dict) and tx.get("hash") not in seen_hashes:
                            seen_hashes.add(tx["hash"])
                            pt = analyzer.classify_tx(tx)
                            analyzer.analyze_tx(pt)
                last_block = current_block
        except Exception:
            pass
        await asyncio.sleep(3)


@cli.command()
@click.argument("tx_hash")
@click.option("--rpc", default=ETH_HTTP_RPC, help="Ethereum HTTP RPC endpoint")
def tx(tx_hash: str, rpc: str):
    """Analyze a specific transaction."""
    client = EthRPC(rpc)
    console.print(f"[dim]Fetching tx {tx_hash}...[/dim]")

    try:
        raw_tx = client.get_transaction(tx_hash)
        if not raw_tx:
            console.print("[bold red]Transaction not found[/bold red]")
            sys.exit(1)

        analyzer = MempoolAnalyzer(client)
        pt = analyzer.classify_tx(raw_tx)
        signals = analyzer.analyze_tx(pt)

        t = Table(title=f"Transaction {format_addr(tx_hash, 12)}", box=box.ROUNDED)
        t.add_column("Field", style="dim")
        t.add_column("Value")
        t.add_row("From", pt.from_addr)
        t.add_row("To", pt.to_addr or "contract creation")
        t.add_row("Value", f"{format_eth(pt.value_eth)} ETH")
        t.add_row("Gas Price", f"{pt.gas_price_gwei:.2f} gwei")
        if pt.max_fee_gwei:
            t.add_row("Max Fee", f"{pt.max_fee_gwei:.2f} gwei")
        t.add_row("Gas Limit", f"{pt.gas_limit:,}")
        t.add_row("Nonce", str(pt.nonce))
        t.add_row("Data Size", f"{pt.data_size} bytes")
        t.add_row("Classification", pt.classification)
        if pt.router_name:
            t.add_row("Router", pt.router_name)
        console.print(t)

        if signals:
            console.print()
            for sig in signals:
                style = "red" if sig.severity == "high" else "yellow" if sig.severity == "medium" else "cyan"
                console.print(Panel(
                    f"[{style}]{sig.description}[/{style}]",
                    title=f"MEV Signal: {sig.signal_type} ({sig.severity})",
                    border_style=style,
                ))

    except RPCError as e:
        console.print(f"[bold red]RPC Error:[/red] {e}")
        sys.exit(1)


@cli.command()
@click.argument("address")
@click.option("--rpc", default=ETH_HTTP_RPC, help="Ethereum HTTP RPC endpoint")
@click.option("--blocks", "-n", default=10, help="Number of blocks to scan")
def watch(address: str, rpc: str, blocks: int):
    """Watch for activity involving an address in recent blocks."""
    client = EthRPC(rpc)
    address = address.lower()
    console.print(f"[dim]Scanning last {blocks} blocks for {format_addr(address)}...[/dim]")

    latest = client.get_block_number()
    found = []

    with console.status("[bold green]Scanning..."):
        for i in range(blocks):
            block = client.get_block(latest - i, full_tx=True)
            if not block:
                continue
            for tx in block.get("transactions", []):
                if isinstance(tx, str):
                    continue
                frm = (tx.get("from") or "").lower()
                to = (tx.get("to") or "").lower()
                if frm == address or to == address:
                    val = int(tx.get("value", "0x0"), 16) / 1e18
                    found.append({
                        "hash": tx.get("hash", ""),
                        "direction": "OUT" if frm == address else "IN",
                        "counterparty": to if frm == address else frm,
                        "value_eth": val,
                        "block": latest - i,
                    })

    if not found:
        console.print(f"[yellow]No activity found for {address} in last {blocks} blocks[/yellow]")
        return

    t = Table(title=f"Activity for {format_addr(address)}", box=box.ROUNDED)
    t.add_column("Block", justify="right")
    t.add_column("Direction")
    t.add_column("Counterparty", width=14)
    t.add_column("Value (ETH)", justify="right")

    for entry in found:
        dir_style = "green" if entry["direction"] == "IN" else "red"
        t.add_row(
            str(entry["block"]),
            f"[{dir_style}]{entry['direction']}[/{dir_style}]",
            format_addr(entry["counterparty"]),
            f"{format_eth(entry['value_eth'])}",
        )
    console.print(t)


@cli.command()
@click.option("--rpc", default=ETH_HTTP_RPC, help="Ethereum HTTP RPC endpoint")
def gas(rpc: str):
    """Show current gas price and fee history."""
    client = EthRPC(rpc)

    gas_price = client.get_gas_price()
    gas_price_gwei = gas_price / 1e9

    try:
        history = client.get_fee_history(block_count=10)
        base_fees = [int(bf, 16) / 1e9 for bf in history.get("baseFeePerGas", [])]
        rewards = history.get("reward", [])
    except Exception:
        base_fees = []
        rewards = []

    console.print()
    t = Table(title="⛽ Gas Price", box=box.ROUNDED)
    t.add_column("Metric", style="dim")
    t.add_column("Value", justify="right")
    t.add_row("Current Gas Price", f"[bold]{gas_price_gwei:.2f}[/bold] gwei")
    if base_fees:
        t.add_row("Latest Base Fee", f"{base_fees[-1]:.2f} gwei")
        t.add_row("Avg Base Fee (10 blocks)", f"{sum(base_fees) / len(base_fees):.2f} gwei")
        t.add_row("Min Base Fee", f"{min(base_fees):.2f} gwei")
        t.add_row("Max Base Fee", f"{max(base_fees):.2f} gwei")
    console.print(t)

    if base_fees:
        console.print()
        t2 = Table(title="📈 Base Fee History (last 10 blocks)", box=box.SIMPLE)
        t2.add_column("Block", justify="right", style="dim")
        t2.add_column("Base Fee (gwei)", justify="right")
        t2.add_column("Priority (gwei)", justify="right")
        t2.add_column("Visual", ratio=1)
        max_fee = max(base_fees) if base_fees else 1
        for i, bf in enumerate(base_fees):
            bar_len = int((bf / max_fee) * 30) if max_fee > 0 else 0
            bar = "█" * bar_len
            reward_str = ""
            if rewards and i < len(rewards) and rewards[i]:
                avg_r = sum(int(r, 16) for r in rewards[i]) / len(rewards[i]) / 1e9
                reward_str = f"{avg_r:.2f}"
            t2.add_row(f"-{len(base_fees) - i}", f"{bf:.2f}", reward_str, f"[green]{bar}[/green]")
        console.print(t2)

    console.print()


def main():
    cli()


if __name__ == "__main__":
    main()
