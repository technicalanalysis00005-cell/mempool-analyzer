# Mempool Analyzer

Real-time Ethereum mempool monitoring, gas tracking, and MEV detection.

Connects to Ethereum nodes via JSON-RPC and WebSocket to analyze pending transactions, detect sandwich attacks, frontrunning, gas price spikes, and large value transfers.

## Features

- **Live Mempool Monitoring** — WebSocket subscription to `newPendingTransactions` with real-time classification
- **Block Analysis** — Scan recent blocks for gas utilization, DEX swaps, and large transfers
- **MEV Detection** — Identify sandwich attacks, frontrunning, and tx speedups
- **Gas Tracking** — Rolling 5-minute window with mean, median, P90, and max gas prices
- **Transaction Classification** — Auto-categorize: DEX swaps, contract calls, transfers, MEV bots
- **Address Watch** — Monitor specific addresses for incoming/outgoing activity
- **Rich Terminal UI** — Color-coded panels, tables, and live-updating dashboard

## Install

```bash
git clone https://github.com/technicalanalysis00005-cell/mempool-analyzer.git
cd mempool-analyzer
pip install -e .
```

Or just install dependencies:

```bash
pip install -r requirements.txt
```

## Usage

### Analyze Recent Blocks

```bash
mempool blocks --blocks 10
```

Output: gas utilization per block, large transfers, DEX swap activity.

### Live Mempool Monitor

```bash
# Monitor for 120 seconds
mempool live --duration 120

# Custom RPC endpoints
mempool live --ws wss://your-node.example.com/ws --rpc https://your-node.example.com

# Lower large transfer threshold
mempool live --min-value 5.0
```

Requires a WebSocket-enabled Ethereum node. Falls back to block polling if WS unavailable.

### Analyze a Specific Transaction

```bash
mempool tx 0xabc123...
```

Shows: sender, receiver, value, gas, classification, and any MEV signals.

### Watch an Address

```bash
# Scan last 20 blocks for activity involving this address
mempool watch 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045 --blocks 20
```

### Check Gas Prices

```bash
mempool gas
```

Shows current gas price, base fee history, and priority fee trends.

## Configuration

All options configurable via environment variables:

| Variable | Default | Description |
|---|---|---|
| `ETH_HTTP_RPC` | `https://eth.llamarpc.com` | HTTP RPC endpoint |
| `ETH_WS_RPC` | `wss://ethereum-rpc.publicnode.com` | WebSocket RPC endpoint |
| `LARGE_VALUE_ETH` | `10.0` | Threshold for flagging large transfers |
| `HIGH_GAS_MULTIPLIER` | `2.0` | Gas price multiplier to flag as "high" |
| `SANDWICH_WINDOW_SEC` | `12` | Time window for sandwich detection |

## Architecture

```
mempool_analyzer/
├── __init__.py       # Package metadata
├── config.py         # Constants, RPC endpoints, known addresses
├── rpc.py            # JSON-RPC HTTP client + WebSocket subscriber
├── analyzer.py       # Core analysis: classification, MEV detection, stats
├── display.py        # Rich terminal rendering
└── cli.py            # Click CLI commands
```

### MEV Detection Logic

**Frontrunning**: Same DEX router receives multiple swap txs in quick succession with escalating gas prices.

**Sandwich**: Same sender submits two swap txs to the same router within 24 seconds (buy before + sell after victim tx).

**Speedup**: Sender replaces a pending tx with higher gas (same nonce).

### Known Addresses

The analyzer recognizes:
- **DEX Routers**: Uniswap V2/V3, 1inch, 0x, SushiSwap, MetaMask Swap
- **MEV Bots**: Jaredfromsubway and other known bot addresses

Add custom addresses in `config.py`.

## Public RPC Endpoints

Default endpoints are free, rate-limited public RPCs. For production use:

- [Alchemy](https://www.alchemy.com/) — 300M compute units/month free
- [Infura](https://infura.io/) — 100K requests/day free
- [QuickNode](https://www.quicknode.com/) — 1 endpoint free
- [Ankr](https://www.ankr.com/) — Public RPC with generous limits

## Limitations

- Public RPCs may not support `txpool_content` — live mode uses `newPendingTransactions` subscription
- WebSocket endpoints required for real-time monitoring (falls back to polling otherwise)
- MEV detection is heuristic-based; not all patterns are caught
- Known address lists are static; add your own in `config.py`

## License

MIT
