"""Detection algorithms for mempool anomalies."""

import time
from dataclasses import dataclass, field
from typing import Optional

from mempool_analyzer.rpc import EthereumRPC, ETH_DECIMAL, GWEI_DECIMAL


@dataclass
class WhaleTransfer:
    """A large ETH transfer detected in a block."""
    tx_hash: str
    block: int
    timestamp: int
    from_addr: str
    to_addr: str
    value_eth: float
    gas_price_gwei: float
    is_contract_creation: bool


@dataclass
class GasSpike:
    """A block with unusually high gas prices."""
    block: int
    timestamp: int
    base_fee_gwei: float
    avg_gas_price_gwei: float
    max_gas_price_gwei: float
    tx_count: int
    gas_used_pct: float


@dataclass
class MevSandwich:
    """A potential MEV sandwich attack pattern."""
    block: int
    victim_tx: str
    frontrun_tx: str
    backrun_tx: str
    attacker: str
    token: str
    profit_estimate_eth: float


@dataclass
class LargeApproval:
    """A suspicious unlimited token approval."""
    tx_hash: str
    block: int
    owner: str
    spender: str
    token: str


@dataclass
class MempoolSnapshot:
    """Point-in-time mempool statistics."""
    timestamp: int
    block_number: int
    gas_price_wei: int
    base_fee_gwei: float
    pending_tx_count: int
    recent_blocks: int
    avg_block_time: float
    avg_tx_per_block: float
    avg_gas_used_pct: float
    whale_transfers: list = field(default_factory=list)
    gas_spikes: list = field(default_factory=list)
    mev_sandwiches: list = field(default_factory=list)


def wei_to_eth(wei: int) -> float:
    return wei / ETH_DECIMAL


def wei_to_gwei(wei: int) -> float:
    return wei / GWEI_DECIMAL


def shorten_addr(addr: str) -> str:
    if not addr or len(addr) < 10:
        return addr or "N/A"
    return f"{addr[:6]}...{addr[-4:]}"


class MempoolAnalyzer:
    """Analyzes Ethereum mempool and recent blocks for anomalies."""

    def __init__(
        self,
        rpc: EthereumRPC,
        whale_threshold_eth: float = 100.0,
        gas_spike_multiplier: float = 2.0,
    ):
        self.rpc = rpc
        self.whale_threshold = whale_threshold_eth
        self.gas_spike_mult = gas_spike_multiplier

    def scan_recent_blocks(self, count: int = 10) -> MempoolSnapshot:
        """Scan recent blocks and build a snapshot."""
        ts = int(time.time())
        blocks = self.rpc.get_recent_blocks(count)

        if not blocks:
            raise RuntimeError("Failed to fetch blocks")

        latest_block = int(blocks[0]["number"], 16)
        timestamps = []
        all_txs = []
        gas_used_pcts = []

        for block in blocks:
            block_ts = int(block["timestamp"], 16)
            block_num = int(block["number"], 16)
            gas_used = int(block["gasUsed"], 16)
            gas_limit = int(block["gasLimit"], 16)
            base_fee = int(block.get("baseFeePerGas", "0x0"), 16)

            timestamps.append(block_ts)
            gas_used_pcts.append(gas_used / gas_limit * 100 if gas_limit else 0)

            txs = block.get("transactions", [])
            for tx in txs:
                if isinstance(tx, dict):
                    tx["_block"] = block_num
                    tx["_timestamp"] = block_ts
                    tx["_base_fee"] = base_fee
                    all_txs.append(tx)

        # Compute averages
        block_times = []
        for i in range(len(timestamps) - 1):
            diff = timestamps[i] - timestamps[i + 1]
            if diff > 0:
                block_times.append(diff)

        avg_block_time = sum(block_times) / len(block_times) if block_times else 12.0
        avg_tx_per_block = len(all_txs) / len(blocks) if blocks else 0
        avg_gas_used = sum(gas_used_pcts) / len(gas_used_pcts) if gas_used_pcts else 0

        # Current gas price
        try:
            gas_price = self.rpc.get_gas_price()
        except Exception:
            gas_price = 0

        # Base fee from latest block
        base_fee_raw = int(blocks[0].get("baseFeePerGas", "0x0"), 16)
        base_fee_gwei = wei_to_gwei(base_fee_raw)

        # Pending tx count (best effort)
        pending = self.rpc.get_pending_tx_count()

        # Detect anomalies
        whales = self._detect_whale_transfers(all_txs)
        spikes = self._detect_gas_spikes(blocks)
        mevs = self._detect_mev_sandwiches(all_txs)

        return MempoolSnapshot(
            timestamp=ts,
            block_number=latest_block,
            gas_price_wei=gas_price,
            base_fee_gwei=base_fee_gwei,
            pending_tx_count=pending,
            recent_blocks=len(blocks),
            avg_block_time=avg_block_time,
            avg_tx_per_block=avg_tx_per_block,
            avg_gas_used_pct=avg_gas_used,
            whale_transfers=whales,
            gas_spikes=spikes,
            mev_sandwiches=mevs,
        )

    def _detect_whale_transfers(self, txs: list) -> list:
        """Find ETH transfers above the whale threshold."""
        whales = []
        for tx in txs:
            value = int(tx.get("value", "0x0"), 16)
            value_eth = wei_to_eth(value)

            if value_eth >= self.whale_threshold:
                gas_price = int(tx.get("gasPrice", "0x0"), 16)
                to_addr = tx.get("to", "")
                whales.append(WhaleTransfer(
                    tx_hash=tx["hash"],
                    block=tx.get("_block", 0),
                    timestamp=tx.get("_timestamp", 0),
                    from_addr=tx.get("from", ""),
                    to_addr=to_addr or "CONTRACT_CREATION",
                    value_eth=value_eth,
                    gas_price_gwei=wei_to_gwei(gas_price),
                    is_contract_creation=to_addr is None or to_addr == "",
                ))

        whales.sort(key=lambda w: w.value_eth, reverse=True)
        return whales

    def _detect_gas_spikes(self, blocks: list) -> list:
        """Find blocks with unusually high gas prices."""
        if len(blocks) < 2:
            return []

        # Compute average max gas price across blocks
        max_prices = []
        for block in blocks:
            txs = block.get("transactions", [])
            if not txs:
                continue
            prices = []
            for tx in txs:
                if isinstance(tx, dict):
                    gp = int(tx.get("gasPrice", "0x0"), 16)
                    if gp > 0:
                        prices.append(gp)
            if prices:
                max_prices.append(max(prices))

        if not max_prices:
            return []

        avg_max = sum(max_prices) / len(max_prices)
        threshold = avg_max * self.gas_spike_mult

        spikes = []
        for block in blocks:
            txs = block.get("transactions", [])
            if not txs:
                continue

            prices = []
            for tx in txs:
                if isinstance(tx, dict):
                    gp = int(tx.get("gasPrice", "0x0"), 16)
                    if gp > 0:
                        prices.append(gp)

            if not prices:
                continue

            block_max = max(prices)
            if block_max > threshold:
                base_fee = int(block.get("baseFeePerGas", "0x0"), 16)
                gas_used = int(block["gasUsed"], 16)
                gas_limit = int(block["gasLimit"], 16)

                spikes.append(GasSpike(
                    block=int(block["number"], 16),
                    timestamp=int(block["timestamp"], 16),
                    base_fee_gwei=wei_to_gwei(base_fee),
                    avg_gas_price_gwei=wei_to_gwei(sum(prices) // len(prices)),
                    max_gas_price_gwei=wei_to_gwei(block_max),
                    tx_count=len(txs),
                    gas_used_pct=gas_used / gas_limit * 100 if gas_limit else 0,
                ))

        return spikes

    def _detect_mev_sandwiches(self, txs: list) -> list:
        """Detect potential MEV sandwich attacks.

        Heuristic: In the same block, find 3-txs pattern where:
        1. Same sender address has tx before and after a DEX swap
        2. The sender's txs interact with the same DEX router
        3. The middle tx is a large swap
        """
        # Known DEX router addresses (lowercase)
        DEX_ROUTERS = {
            "0x7a250d5630b4cf539739df2c5dacb4c659f2488d",  # Uniswap V2
            "0xe592427a0aece92de3edee1f18e0157c05861564",  # Uniswap V3
            "0x68b3465833fb72a70ecdf485e0e4c7bd8665fc45",  # Uniswap Universal Router
            "0xdef171fe48cf0115b1d80b88dc8eab59176fee57",  # 0x Exchange
            "0x1111111254fb6c44bac0bed2854e76f90643097d",  # 1inch V4
            "0x1111111254eeb25477b68fb85ed929f73a960582",  # 1inch V5
            "0xd9e1ce17f2641f24ae83637ab66a2cca9c378b9f",  # SushiSwap
        }

        sandwiches = []
        # Group txs by block
        blocks = {}
        for tx in txs:
            blk = tx.get("_block", 0)
            if blk not in blocks:
                blocks[blk] = []
            blocks[blk].append(tx)

        for block_num, block_txs in blocks.items():
            # Find DEX interactions
            dex_txs = []
            for tx in block_txs:
                to = (tx.get("to") or "").lower()
                if to in DEX_ROUTERS:
                    value = int(tx.get("value", "0x0"), 16)
                    input_data = tx.get("input", "0x")
                    # Check if it's a swap (has method ID for swapExactETHForTokens, etc.)
                    swap_methods = [
                        "0x7ff36ab5",  # swapExactETHForTokens
                        "0xfb3bdb41",  # swapETHForExactTokens
                        "0x38ed1739",  # swapExactTokensForTokens
                        "0x8803dbee",  # swapTokensForExactTokens
                        "0x5c11d795",  # swapExactTokensForETH
                        "0x18cbafe5",  # swapExactTokensForETHSupportingFeeOnTransferTokens
                        "0xb6f9de95",  # swapExactETHForTokensSupportingFeeOnTransferTokens
                    ]
                    method_id = input_data[:10] if len(input_data) >= 10 else ""
                    if method_id in swap_methods or value > 0:
                        dex_txs.append(tx)

            if len(dex_txs) < 3:
                continue

            # Look for sandwich pattern: same sender before and after different sender's swap
            for i in range(len(dex_txs) - 2):
                tx_a = dex_txs[i]
                tx_c = dex_txs[i + 2]
                tx_b = dex_txs[i + 1]

                sender_a = (tx_a.get("from") or "").lower()
                sender_b = (tx_b.get("from") or "").lower()
                sender_c = (tx_c.get("from") or "").lower()

                # Frontrun and backrun by same address, victim is different
                if sender_a == sender_c and sender_a != sender_b:
                    value_b = wei_to_eth(int(tx_b.get("value", "0x0"), 16))
                    value_a = wei_to_eth(int(tx_a.get("value", "0x0"), 16))

                    profit = abs(value_b - value_a) if value_b > 1 else 0

                    sandwiches.append(MevSandwich(
                        block=block_num,
                        victim_tx=tx_b["hash"],
                        frontrun_tx=tx_a["hash"],
                        backrun_tx=tx_c["hash"],
                        attacker=sender_a,
                        token="ETH/ERC20",
                        profit_estimate_eth=profit,
                    ))

        return sandwiches

    def analyze_single_block(self, block_number: int) -> dict:
        """Deep analysis of a single block."""
        block = self.rpc.get_block(hex(block_number), True)
        if not block:
            return {}

        txs = block.get("transactions", [])
        base_fee = int(block.get("baseFeePerGas", "0x0"), 16)
        gas_used = int(block["gasUsed"], 16)
        gas_limit = int(block["gasLimit"], 16)

        values = []
        gas_prices = []
        contracts_created = 0
        failed_txs = 0

        for tx in txs:
            if isinstance(tx, dict):
                val = int(tx.get("value", "0x0"), 16)
                gp = int(tx.get("gasPrice", "0x0"), 16)
                values.append(val)
                gas_prices.append(gp)
                if not tx.get("to"):
                    contracts_created += 1

        # Get receipts for failure count
        # (skipping for speed — would need N extra RPC calls)

        total_value = sum(values) / ETH_DECIMAL
        avg_gas = sum(gas_prices) / len(gas_prices) / GWEI_DECIMAL if gas_prices else 0
        max_gas = max(gas_prices) / GWEI_DECIMAL if gas_prices else 0

        return {
            "block": block_number,
            "timestamp": int(block["timestamp"], 16),
            "tx_count": len(txs),
            "gas_used": gas_used,
            "gas_limit": gas_limit,
            "gas_used_pct": gas_used / gas_limit * 100 if gas_limit else 0,
            "base_fee_gwei": base_fee / GWEI_DECIMAL,
            "total_value_eth": total_value,
            "avg_gas_price_gwei": avg_gas,
            "max_gas_price_gwei": max_gas,
            "contracts_created": contracts_created,
            "miner": block.get("miner", ""),
        }
