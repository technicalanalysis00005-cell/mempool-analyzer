"""CLI entry point for mempool-analyzer."""

import argparse
import sys
import time

from mempool_analyzer.rpc import EthereumRPC, RPCError
from mempool_analyzer.detector import MempoolAnalyzer
from mempool_analyzer.display import (
    print_snapshot,
    print_block_analysis,
    print_json,
    C,
)


def main():
    parser = argparse.ArgumentParser(
        prog="mempool-analyzer",
        description="Ethereum mempool analyzer — detect whale transfers, gas spikes, and MEV activity.",
    )
    parser.add_argument(
        "--rpc", "-r",
        help="Ethereum RPC endpoint URL (default: auto-select from public endpoints)",
    )
    parser.add_argument(
        "--blocks", "-b",
        type=int,
        default=10,
        help="Number of recent blocks to scan (default: 10)",
    )
    parser.add_argument(
        "--whale", "-w",
        type=float,
        default=100.0,
        help="Whale threshold in ETH (default: 100)",
    )
    parser.add_argument(
        "--spike-mult", "-s",
        type=float,
        default=2.0,
        help="Gas spike multiplier vs average (default: 2.0)",
    )
    parser.add_argument(
        "--block", "-B",
        type=int,
        help="Analyze a specific block number",
    )
    parser.add_argument(
        "--json", "-j",
        action="store_true",
        dest="json_output",
        help="Output as JSON",
    )
    parser.add_argument(
        "--watch", "-W",
        action="store_true",
        help="Continuously monitor (refresh every ~12 seconds)",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Disable colored output",
    )

    args = parser.parse_args()

    if args.no_color:
        C.disable()

    try:
        rpc = EthereumRPC(rpc_url=args.rpc)
    except RPCError as e:
        print(f"{C.RED}Error: {e}{C.RESET}", file=sys.stderr)
        sys.exit(1)

    analyzer = MempoolAnalyzer(
        rpc=rpc,
        whale_threshold_eth=args.whale,
        gas_spike_multiplier=args.spike_mult,
    )

    # Single block analysis mode
    if args.block is not None:
        try:
            analysis = analyzer.analyze_single_block(args.block)
            if args.json_output:
                import json
                print(json.dumps(analysis, indent=2))
            else:
                print_block_analysis(analysis)
        except RPCError as e:
            print(f"{C.RED}Error: {e}{C.RESET}", file=sys.stderr)
            sys.exit(1)
        return

    # Watch mode
    if args.watch:
        print(f"{C.CYAN}Watching mempool... (Ctrl+C to stop){C.RESET}\n")
        try:
            while True:
                try:
                    snapshot = analyzer.scan_recent_blocks(args.blocks)
                    # Clear screen
                    print("\033[2J\033[H", end="")
                    if args.json_output:
                        print_json(snapshot)
                    else:
                        print_snapshot(snapshot)
                    time.sleep(12)
                except RPCError as e:
                    print(f"{C.YELLOW}Warning: {e} — retrying...{C.RESET}")
                    time.sleep(5)
        except KeyboardInterrupt:
            print(f"\n{C.DIM}Stopped.{C.RESET}")
            return

    # Single scan
    try:
        snapshot = analyzer.scan_recent_blocks(args.blocks)
        if args.json_output:
            print_json(snapshot)
        else:
            print_snapshot(snapshot)
    except RPCError as e:
        print(f"{C.RED}Error: {e}{C.RESET}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
