"""Core mempool analysis engine — gas tracking, MEV detection, large transfers."""

import time
import statistics
from dataclasses import dataclass, field
from collections import defaultdict
from typing import Optional

from .config import (
    LARGE_VALUE_ETH,
    HIGH_GAS_MULTIPLIER,
    KNOWN_ROUTERS,
    KNOWN_MEV_BOTS,
)
from .rpc import EthRPC


def wei_to_eth(wei: int | str) -> float:
    """Convert wei to ETH."""
    if isinstance(wei, str):
        wei = int(wei, 16) if wei.startswith("0x") else int(wei)
    return wei / 1e18


def hex_to_int(val: str | None) -> Optional[int]:
    if val is None:
        return None
    return int(val, 16) if isinstance(val, str) and val.startswith("0x") else int(val)


@dataclass
class PendingTx:
    """Parsed pending transaction."""
    hash: str
    from_addr: str
    to_addr: Optional[str]
    value_eth: float
    gas_price_gwei: float
    max_fee_gwei: Optional[float]
    gas_limit: int
    nonce: int
    data_size: int
    is_contract_creation: bool
    timestamp: float = field(default_factory=time.time)
    classification: str = "unknown"
    router_name: Optional[str] = None


@dataclass
class GasStats:
    """Gas price statistics over a time window."""
    samples: list[float] = field(default_factory=list)
    timestamps: list[float] = field(default_factory=list)

    def add(self, gwei: float):
        now = time.time()
        self.samples.append(gwei)
        self.timestamps.append(now)
        # Keep last 5 minutes
        cutoff = now - 300
        while self.timestamps and self.timestamps[0] < cutoff:
            self.timestamps.pop(0)
            self.samples.pop(0)

    @property
    def count(self) -> int:
        return len(self.samples)

    @property
    def mean(self) -> float:
        return statistics.mean(self.samples) if self.samples else 0.0

    @property
    def median(self) -> float:
        return statistics.median(self.samples) if self.samples else 0.0

    @property
    def p90(self) -> float:
        if not self.samples:
            return 0.0
        sorted_s = sorted(self.samples)
        idx = int(len(sorted_s) * 0.9)
        return sorted_s[min(idx, len(sorted_s) - 1)]

    @property
    def max_val(self) -> float:
        return max(self.samples) if self.samples else 0.0

    @property
    def min_val(self) -> float:
        return min(self.samples) if self.samples else 0.0


@dataclass
class MEVSignal:
    """Detected MEV activity."""
    signal_type: str  # sandwich, frontrun, backrun, dex_arb
    tx_hash: str
    description: str
    severity: str  # low, medium, high
    timestamp: float = field(default_factory=time.time)
    details: dict = field(default_factory=dict)


@dataclass
class LargeTransfer:
    """Large value transfer detected."""
    tx_hash: str
    from_addr: str
    to_addr: str
    value_eth: float
    timestamp: float = field(default_factory=time.time)


@dataclass
class AnalyzerStats:
    """Running statistics for the analyzer session."""
    total_seen: int = 0
    total_value_eth: float = 0.0
    by_classification: dict = field(default_factory=lambda: defaultdict(int))
    large_transfers: list = field(default_factory=list)
    mev_signals: list = field(default_factory=list)
    gas_stats: GasStats = field(default_factory=GasStats)
    high_gas_txs: list = field(default_factory=list)
    start_time: float = field(default_factory=time.time)

    @property
    def duration(self) -> float:
        return time.time() - self.start_time

    @property
    def tx_per_sec(self) -> float:
        d = self.duration
        return self.total_seen / d if d > 0 else 0.0


class MempoolAnalyzer:
    """Analyzes pending transactions for patterns and anomalies."""

    def __init__(self, rpc: EthRPC):
        self.rpc = rpc
        self.stats = AnalyzerStats()
        self._recent_to_addrs: dict[str, list[str]] = defaultdict(list)  # to -> [from]
        self._recent_nonces: dict[str, list[int]] = defaultdict(list)  # from -> [nonce]
        self._pending_by_hash: dict[str, PendingTx] = {}
        self._current_base_fee: Optional[float] = None

    def classify_tx(self, tx: dict) -> PendingTx:
        """Parse and classify a raw transaction dict."""
        value_raw = hex_to_int(tx.get("value", "0x0")) or 0
        gas_price_raw = hex_to_int(tx.get("gasPrice", "0x0")) or 0
        max_fee_raw = hex_to_int(tx.get("maxFeePerGas"))
        gas_limit = hex_to_int(tx.get("gas", "0x0")) or 0
        nonce = hex_to_int(tx.get("nonce", "0x0")) or 0
        to_addr = (tx.get("to") or "").lower() if tx.get("to") else None
        from_addr = (tx.get("from") or "").lower()
        data = tx.get("input", "0x")
        data_size = (len(data) - 2) // 2 if data.startswith("0x") else len(data) // 2

        pt = PendingTx(
            hash=tx.get("hash", ""),
            from_addr=from_addr,
            to_addr=to_addr,
            value_eth=wei_to_eth(value_raw),
            gas_price_gwei=gas_price_raw / 1e9,
            max_fee_gwei=(max_fee_raw / 1e9) if max_fee_raw else None,
            gas_limit=gas_limit,
            nonce=nonce,
            data_size=data_size,
            is_contract_creation=to_addr is None,
        )

        # Classify
        if pt.is_contract_creation:
            pt.classification = "contract_creation"
        elif to_addr in KNOWN_ROUTERS:
            pt.classification = "dex_swap"
            pt.router_name = KNOWN_ROUTERS[to_addr]
        elif to_addr in KNOWN_MEV_BOTS:
            pt.classification = "mev_bot"
        elif from_addr in KNOWN_MEV_BOTS:
            pt.classification = "mev_bot"
        elif data_size > 4 and to_addr:
            pt.classification = "contract_call"
        elif pt.value_eth > 0 and data_size <= 4:
            pt.classification = "transfer"
        elif pt.value_eth == 0 and data_size <= 4:
            pt.classification = "empty"

        return pt

    def analyze_tx(self, pt: PendingTx) -> list[MEVSignal]:
        """Run analysis on a classified tx. Returns any MEV signals detected."""
        signals = []

        # Update stats
        self.stats.total_seen += 1
        self.stats.total_value_eth += pt.value_eth
        self.stats.by_classification[pt.classification] += 1
        self.stats.gas_stats.add(pt.gas_price_gwei)

        # Track for pattern detection
        self._pending_by_hash[pt.hash] = pt
        if pt.to_addr:
            self._recent_to_addrs[pt.to_addr].append(pt.from_addr)
            # Keep only recent entries
            if len(self._recent_to_addrs[pt.to_addr]) > 20:
                self._recent_to_addrs[pt.to_addr] = self._recent_to_addrs[pt.to_addr][-20:]
        self._recent_nonces[pt.from_addr].append(pt.nonce)
        if len(self._recent_nonces[pt.from_addr]) > 10:
            self._recent_nonces[pt.from_addr] = self._recent_nonces[pt.from_addr][-10:]

        # Large value transfer
        if pt.value_eth >= LARGE_VALUE_ETH:
            lt = LargeTransfer(
                tx_hash=pt.hash,
                from_addr=pt.from_addr,
                to_addr=pt.to_addr or "contract_creation",
                value_eth=pt.value_eth,
            )
            self.stats.large_transfers.append(lt)

        # High gas detection
        avg_gas = self.stats.gas_stats.mean
        if avg_gas > 0 and pt.gas_price_gwei > avg_gas * HIGH_GAS_MULTIPLIER:
            self.stats.high_gas_txs.append(pt)

        # MEV pattern: Frontrunning detection
        # If same target contract gets multiple swap txs in quick succession with escalating gas
        if pt.classification == "dex_swap" and pt.to_addr:
            recent_senders = self._recent_to_addrs.get(pt.to_addr, [])
            if len(recent_senders) >= 2:
                # Check if gas is escalating (frontrun pattern)
                recent_same_target = [
                    t for t in self._pending_by_hash.values()
                    if t.to_addr == pt.to_addr
                    and t.classification == "dex_swap"
                    and t.hash != pt.hash
                    and time.time() - t.timestamp < 12
                ]
                if recent_same_target:
                    higher_gas = [
                        t for t in recent_same_target
                        if t.gas_price_gwei < pt.gas_price_gwei
                    ]
                    if higher_gas:
                        sig = MEVSignal(
                            signal_type="frontrun",
                            tx_hash=pt.hash,
                            description=f"Frontrun: gas {pt.gas_price_gwei:.2f} gwei vs prior {higher_gas[0].gas_price_gwei:.2f} gwei on {pt.router_name or pt.to_addr[:10]}",
                            severity="medium",
                            details={
                                "victim_tx": higher_gas[0].hash,
                                "gas_diff": pt.gas_price_gwei - higher_gas[0].gas_price_gwei,
                            }
                        )
                        signals.append(sig)
                        self.stats.mev_signals.append(sig)

        # Sandwich detection: same router, same from, two txs close together
        if pt.classification == "dex_swap" and pt.to_addr:
            same_sender_swaps = [
                t for t in self._pending_by_hash.values()
                if t.from_addr == pt.from_addr
                and t.to_addr == pt.to_addr
                and t.hash != pt.hash
                and time.time() - t.timestamp < 24
            ]
            if same_sender_swaps:
                for prior in same_sender_swaps:
                    sig = MEVSignal(
                        signal_type="sandwich",
                        tx_hash=pt.hash,
                        description=f"Sandwich candidate: same sender {pt.from_addr[:10]}... sent 2 swaps to {pt.router_name or pt.to_addr[:10]} within {abs(time.time() - prior.timestamp):.1f}s",
                        severity="high",
                        details={"pair_tx": prior.hash}
                    )
                    signals.append(sig)
                    self.stats.mev_signals.append(sig)
                    break  # One signal per tx is enough

        # Nonce replacement (speedup / cancel)
        nonces = self._recent_nonces.get(pt.from_addr, [])
        if nonces.count(pt.nonce) > 1:
            old_nonce_txs = [
                t for t in self._pending_by_hash.values()
                if t.from_addr == pt.from_addr
                and t.nonce == pt.nonce
                and t.hash != pt.hash
            ]
            if old_nonce_txs:
                old_tx = old_nonce_txs[-1]
                if pt.gas_price_gwei > old_tx.gas_price_gwei:
                    sig = MEVSignal(
                        signal_type="speedup",
                        tx_hash=pt.hash,
                        description=f"Tx speedup: nonce {pt.nonce} replaced with higher gas ({pt.gas_price_gwei:.2f} vs {old_tx.gas_price_gwei:.2f} gwei)",
                        severity="low",
                        details={"replaced_tx": old_tx.hash}
                    )
                    signals.append(sig)

        return signals

    def prune_old(self, max_age_sec: int = 120):
        """Remove old entries from tracking dicts."""
        cutoff = time.time() - max_age_sec
        stale_hashes = [
            h for h, t in self._pending_by_hash.items()
            if t.timestamp < cutoff
        ]
        for h in stale_hashes:
            del self._pending_by_hash[h]

    def get_summary(self) -> dict:
        """Return current analysis summary."""
        s = self.stats
        return {
            "duration_sec": round(s.duration, 1),
            "total_txs": s.total_seen,
            "tx_per_sec": round(s.tx_per_sec, 2),
            "total_value_eth": round(s.total_value_eth, 4),
            "gas_stats": {
                "samples": s.gas_stats.count,
                "mean_gwei": round(s.gas_stats.mean, 2),
                "median_gwei": round(s.gas_stats.median, 2),
                "p90_gwei": round(s.gas_stats.p90, 2),
                "max_gwei": round(s.gas_stats.max_val, 2),
            },
            "classifications": dict(s.by_classification),
            "large_transfers": len(s.large_transfers),
            "mev_signals": len(s.mev_signals),
            "mev_by_type": dict(
                defaultdict(int, {
                    sig.signal_type: sum(1 for m in s.mev_signals if m.signal_type == sig.signal_type)
                    for sig in s.mev_signals
                })
            ) if s.mev_signals else {},
        }


def analyze_recent_blocks(rpc: EthRPC, num_blocks: int = 5) -> dict:
    """Analyze recent blocks for gas and activity summary (no WS needed)."""
    latest = rpc.get_block_number()
    blocks = []
    total_txs = 0
    total_gas_used = 0
    gas_prices = []
    large_txs = []
    dex_txs = []

    for i in range(num_blocks):
        block_num = latest - i
        block = rpc.get_block(block_num, full_tx=True)
        if not block:
            continue

        txs = block.get("transactions", [])
        base_fee = hex_to_int(block.get("baseFeePerGas")) or 0
        gas_used = hex_to_int(block.get("gasUsed")) or 0
        gas_limit = hex_to_int(block.get("gasLimit")) or 0

        block_info = {
            "number": block_num,
            "timestamp": hex_to_int(block.get("timestamp")) or 0,
            "tx_count": len(txs),
            "gas_used": gas_used,
            "gas_limit": gas_limit,
            "utilization_pct": round((gas_used / gas_limit * 100) if gas_limit else 0, 1),
            "base_fee_gwei": round(base_fee / 1e9, 2),
        }
        blocks.append(block_info)
        total_txs += len(txs)
        total_gas_used += gas_used

        for tx in txs:
            if isinstance(tx, str):
                continue  # Block returned tx hashes only
            gp = hex_to_int(tx.get("gasPrice", "0x0")) or 0
            gas_prices.append(gp / 1e9)
            val = hex_to_int(tx.get("value", "0x0")) or 0
            val_eth = val / 1e18
            to_addr = (tx.get("to") or "").lower() if tx.get("to") else None

            if val_eth >= LARGE_VALUE_ETH:
                large_txs.append({
                    "hash": tx.get("hash", ""),
                    "from": (tx.get("from") or "").lower(),
                    "to": to_addr,
                    "value_eth": round(val_eth, 4),
                    "gas_price_gwei": round(gp / 1e9, 2),
                    "block": block_num,
                })
            if to_addr and to_addr in KNOWN_ROUTERS:
                dex_txs.append({
                    "hash": tx.get("hash", ""),
                    "router": KNOWN_ROUTERS[to_addr],
                    "value_eth": round(val_eth, 4),
                    "block": block_num,
                })

    gas_stats = {}
    if gas_prices:
        sorted_gp = sorted(gas_prices)
        gas_stats = {
            "count": len(gas_prices),
            "mean_gwei": round(statistics.mean(gas_prices), 2),
            "median_gwei": round(statistics.median(gas_prices), 2),
            "min_gwei": round(min(gas_prices), 2),
            "max_gwei": round(max(gas_prices), 2),
            "p90_gwei": round(sorted_gp[int(len(sorted_gp) * 0.9)], 2) if sorted_gp else 0,
        }

    return {
        "latest_block": latest,
        "blocks": blocks,
        "total_txs": total_txs,
        "avg_gas_utilization": round(
            sum(b["utilization_pct"] for b in blocks) / len(blocks), 1
        ) if blocks else 0,
        "gas_price_stats": gas_stats,
        "large_transfers": large_txs[:20],
        "dex_swaps": dex_txs[:20],
    }
