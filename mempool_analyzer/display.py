"""Terminal display formatting for mempool analysis results."""

import sys
import time
from typing import Optional

from mempool_analyzer.detector import (
    MempoolSnapshot,
    WhaleTransfer,
    GasSpike,
    MevSandwich,
    shorten_addr,
)


# ANSI colors
class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    WHITE = "\033[37m"
    BG_RED = "\033[41m"
    BG_YELLOW = "\033[43m"

    @staticmethod
    def disable():
        for attr in ["RESET", "BOLD", "DIM", "RED", "GREEN", "YELLOW",
                      "BLUE", "MAGENTA", "CYAN", "WHITE", "BG_RED", "BG_YELLOW"]:
            setattr(C, attr, "")


# Disable colors if not a terminal
if not sys.stdout.isatty():
    C.disable()


def print_header(text: str):
    width = 60
    print()
    print(f"{C.CYAN}{'=' * width}{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}  {text}{C.RESET}")
    print(f"{C.CYAN}{'=' * width}{C.RESET}")


def print_section(text: str):
    print(f"\n{C.BOLD}{C.YELLOW}▸ {text}{C.RESET}")
    print(f"{C.DIM}{'─' * 50}{C.RESET}")


def format_eth(value: float) -> str:
    if value >= 1000:
        return f"{value:,.1f} ETH"
    elif value >= 1:
        return f"{value:,.4f} ETH"
    else:
        return f"{value:,.8f} ETH"


def format_gwei(value: float) -> str:
    if value >= 100:
        return f"{value:,.0f} gwei"
    elif value >= 1:
        return f"{value:,.1f} gwei"
    else:
        return f"{value:,.2f} gwei"


def format_timestamp(ts: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ts))


def format_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f}s"
    elif seconds < 3600:
        return f"{seconds / 60:.1f}m"
    else:
        return f"{seconds / 3600:.1f}h"


def gas_price_color(gwei: float) -> str:
    if gwei > 100:
        return C.RED
    elif gwei > 50:
        return C.YELLOW
    elif gwei > 20:
        return C.GREEN
    else:
        return C.CYAN


def print_snapshot(snapshot: MempoolSnapshot):
    """Print a full mempool snapshot to terminal."""
    print_header("MEMPOOL ANALYZER — ETHEREUM")
    print(f"  {C.DIM}Scanned at {format_timestamp(snapshot.timestamp)} UTC{C.RESET}")

    # Overview
    print_section("Network Overview")
    print(f"  Block:         {C.BOLD}#{snapshot.block_number:,}{C.RESET}")
    print(f"  Base Fee:      {gas_price_color(snapshot.base_fee_gwei)}{format_gwei(snapshot.base_fee_gwei)}{C.RESET}")
    print(f"  Gas Price:     {gas_price_color(snapshot.gas_price_wei / 1e9)}{format_gwei(snapshot.gas_price_wei / 1e9)}{C.RESET}")

    if snapshot.pending_tx_count >= 0:
        print(f"  Pending Txs:   {C.BOLD}{snapshot.pending_tx_count:,}{C.RESET}")
    else:
        print(f"  Pending Txs:   {C.DIM}N/A (node doesn't expose txpool){C.RESET}")

    print(f"  Blocks Scanned:{C.BOLD} {snapshot.recent_blocks}{C.RESET}")
    print(f"  Avg Block Time:{C.BOLD} {format_duration(snapshot.avg_block_time)}{C.RESET}")
    print(f"  Avg Txs/Block: {C.BOLD}{snapshot.avg_tx_per_block:.0f}{C.RESET}")
    print(f"  Avg Gas Used:  {C.BOLD}{snapshot.avg_gas_used_pct:.1f}%{C.RESET}")

    # Whale transfers
    if snapshot.whale_transfers:
        print_section(f"Whale Transfers ({len(snapshot.whale_transfers)} detected)")
        for i, w in enumerate(snapshot.whale_transfers[:10]):
            color = C.RED if w.value_eth >= 1000 else C.YELLOW
            print(f"  {color}{format_eth(w.value_eth)}{C.RESET}"
                  f"  {shorten_addr(w.from_addr)} → {shorten_addr(w.to_addr)}"
                  f"  {C.DIM}block #{w.block}{C.RESET}")
            print(f"    {C.DIM}tx: {w.tx_hash[:20]}... | gas: {format_gwei(w.gas_price_gwei)}{C.RESET}")
    else:
        print_section("Whale Transfers")
        print(f"  {C.DIM}No transfers above threshold in scanned blocks{C.RESET}")

    # Gas spikes
    if snapshot.gas_spikes:
        print_section(f"Gas Spikes ({len(snapshot.gas_spikes)} detected)")
        for s in snapshot.gas_spikes:
            print(f"  {C.RED}Block #{s.block}{C.RESET}"
                  f"  max: {C.BOLD}{format_gwei(s.max_gas_price_gwei)}{C.RESET}"
                  f"  avg: {format_gwei(s.avg_gas_price_gwei)}"
                  f"  base: {format_gwei(s.base_fee_gwei)}")
            print(f"    {C.DIM}{s.tx_count} txs | gas used: {s.gas_used_pct:.1f}%{C.RESET}")
    else:
        print_section("Gas Spikes")
        print(f"  {C.DIM}No abnormal gas prices detected{C.RESET}")

    # MEV
    if snapshot.mev_sandwiches:
        print_section(f"Potential MEV Sandwiches ({len(snapshot.mev_sandwiches)} detected)")
        for m in snapshot.mev_sandwiches:
            print(f"  {C.RED}[SANDWICH]{C.RESET} Block #{m.block}")
            print(f"    Attacker: {C.YELLOW}{shorten_addr(m.attacker)}{C.RESET}")
            print(f"    Frontrun: {m.frontrun_tx[:20]}...")
            print(f"    Victim:   {m.victim_tx[:20]}...")
            print(f"    Backrun:  {m.backrun_tx[:20]}...")
    else:
        print_section("MEV Sandwich Detection")
        print(f"  {C.DIM}No sandwich patterns detected in scanned blocks{C.RESET}")

    print()
    print(f"{C.DIM}Tip: Run with --whale 50 to lower threshold, --blocks 20 to scan more{C.RESET}")
    print()


def print_block_analysis(analysis: dict):
    """Print single block analysis."""
    print_header(f"BLOCK #{analysis['block']} ANALYSIS")
    print(f"  Timestamp:     {format_timestamp(analysis['timestamp'])}")
    print(f"  Transactions:  {analysis['tx_count']}")
    print(f"  Gas Used:      {analysis['gas_used']:,} / {analysis['gas_limit']:,} ({analysis['gas_used_pct']:.1f}%)")
    print(f"  Base Fee:      {format_gwei(analysis['base_fee_gwei'])}")
    print(f"  Total Value:   {format_eth(analysis['total_value_eth'])}")
    print(f"  Avg Gas Price: {format_gwei(analysis['avg_gas_price_gwei'])}")
    print(f"  Max Gas Price: {format_gwei(analysis['max_gas_price_gwei'])}")
    print(f"  Contracts:     {analysis['contracts_created']}")
    print(f"  Miner:         {shorten_addr(analysis['miner'])}")
    print()


def print_json(snapshot: MempoolSnapshot):
    """Print snapshot as JSON."""
    import json

    def serialize(obj):
        if hasattr(obj, "__dict__"):
            return {k: v for k, v in obj.__dict__.items() if not k.startswith("_")}
        return str(obj)

    data = {
        "timestamp": snapshot.timestamp,
        "block_number": snapshot.block_number,
        "gas_price_wei": snapshot.gas_price_wei,
        "base_fee_gwei": snapshot.base_fee_gwei,
        "pending_tx_count": snapshot.pending_tx_count,
        "recent_blocks": snapshot.recent_blocks,
        "avg_block_time": snapshot.avg_block_time,
        "avg_tx_per_block": snapshot.avg_tx_per_block,
        "avg_gas_used_pct": snapshot.avg_gas_used_pct,
        "whale_transfers": [serialize(w) for w in snapshot.whale_transfers],
        "gas_spikes": [serialize(s) for s in snapshot.gas_spikes],
        "mev_sandwiches": [serialize(m) for m in snapshot.mev_sandwiches],
    }
    print(json.dumps(data, indent=2))
