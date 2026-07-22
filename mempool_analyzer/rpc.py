"""Ethereum JSON-RPC client for mempool data."""

import json
import time
import urllib.request
import urllib.error
from typing import Any, Optional

# Public Ethereum RPC endpoints (no API key required)
PUBLIC_RPCS = [
    "https://cloudflare-eth.com",
    "https://rpc.ankr.com/eth",
    "https://eth.llamarpc.com",
    "https://1rpc.io/eth",
    "https://eth.drpc.org",
]

ETH_DECIMAL = 10**18
GWEI_DECIMAL = 10**9


class RPCError(Exception):
    """RPC request failed."""
    pass


class EthereumRPC:
    """Ethereum JSON-RPC client with automatic endpoint failover."""

    def __init__(self, rpc_url: Optional[str] = None, timeout: int = 10):
        self.timeout = timeout
        self._request_id = 0

        if rpc_url:
            self.endpoints = [rpc_url]
        else:
            self.endpoints = list(PUBLIC_RPCS)

        self._active_endpoint = None
        self._find_working_endpoint()

    def _find_working_endpoint(self):
        """Try each endpoint until one responds."""
        for endpoint in self.endpoints:
            try:
                result = self._call_raw(endpoint, "eth_blockNumber", [])
                if result:
                    self._active_endpoint = endpoint
                    return
            except Exception:
                continue
        raise RPCError("No working Ethereum RPC endpoint found")

    def _next_id(self) -> int:
        self._request_id += 1
        return self._request_id

    def _call_raw(self, endpoint: str, method: str, params: list) -> Any:
        """Make a raw JSON-RPC call to a specific endpoint."""
        payload = json.dumps({
            "jsonrpc": "2.0",
            "method": method,
            "params": params,
            "id": self._next_id(),
        }).encode()

        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "mempool-analyzer/1.0",
            },
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode())
        except urllib.error.URLError as e:
            raise RPCError(f"RPC request failed: {e}")

        if "error" in data:
            raise RPCError(f"RPC error: {data['error']}")

        return data.get("result")

    def call(self, method: str, params: list) -> Any:
        """Make a JSON-RPC call with failover."""
        errors = []
        for endpoint in self.endpoints:
            try:
                result = self._call_raw(endpoint, method, params)
                self._active_endpoint = endpoint
                return result
            except RPCError as e:
                errors.append(str(e))
                continue
        raise RPCError(f"All endpoints failed: {'; '.join(errors)}")

    @property
    def endpoint(self) -> str:
        return self._active_endpoint or "none"

    def get_block_number(self) -> int:
        """Get latest block number."""
        return int(self.call("eth_blockNumber", []), 16)

    def get_block(self, block_id: str = "latest", full_tx: bool = True) -> dict:
        """Get block by number or tag."""
        return self.call("eth_getBlockByNumber", [block_id, full_tx])

    def get_pending_tx_count(self) -> int:
        """Get pending transaction count from txpool (not all nodes support this)."""
        try:
            result = self.call("txpool_status", [])
            return int(result.get("pending", "0x0"), 16)
        except RPCError:
            return -1  # Not supported

    def get_gas_price(self) -> int:
        """Get current gas price in wei."""
        return int(self.call("eth_gasPrice", []), 16)

    def get_fee_history(self, block_count: int = 20) -> dict:
        """Get fee history for EIP-1559 analysis."""
        return self.call("eth_feeHistory", [
            hex(block_count), "latest", [10, 25, 50, 75, 90]
        ])

    def get_transaction(self, tx_hash: str) -> Optional[dict]:
        """Get transaction by hash."""
        return self.call("eth_getTransactionByHash", [tx_hash])

    def get_transaction_receipt(self, tx_hash: str) -> Optional[dict]:
        """Get transaction receipt."""
        return self.call("eth_getTransactionReceipt", [tx_hash])

    def get_block_txs(self, block_number: int) -> list:
        """Get all transactions in a block."""
        block = self.get_block(hex(block_number), True)
        if block and "transactions" in block:
            return block["transactions"]
        return []

    def get_recent_blocks(self, count: int = 5) -> list:
        """Get recent blocks with transactions."""
        latest = self.get_block_number()
        blocks = []
        for i in range(count):
            block_num = latest - i
            block = self.get_block(hex(block_num), True)
            if block:
                blocks.append(block)
            time.sleep(0.1)  # Rate limiting
        return blocks
