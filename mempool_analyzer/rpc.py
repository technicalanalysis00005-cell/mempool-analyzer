"""Ethereum RPC client — HTTP and WebSocket."""

import json
import time
from typing import Any, Optional

import requests
import websockets
import asyncio

from .config import ETH_HTTP_RPC


class RPCError(Exception):
    """RPC call failed."""
    def __init__(self, code: int, message: str):
        self.code = code
        super().__init__(f"RPC Error {code}: {message}")


class EthRPC:
    """Ethereum JSON-RPC client (HTTP)."""

    def __init__(self, endpoint: str = ETH_HTTP_RPC):
        self.endpoint = endpoint
        self._req_id = 0
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json"})

    def _next_id(self) -> int:
        self._req_id += 1
        return self._req_id

    def call(self, method: str, params: list[Any] | None = None) -> Any:
        """Make an RPC call and return result."""
        payload = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
            "params": params or [],
        }
        resp = self.session.post(self.endpoint, json=payload, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        if "error" in data:
            raise RPCError(data["error"]["code"], data["error"]["message"])
        return data.get("result")

    def get_block_number(self) -> int:
        return int(self.call("eth_blockNumber"), 16)

    def get_block(self, block_id: str | int, full_tx: bool = False) -> dict:
        if isinstance(block_id, int):
            block_id = hex(block_id)
        return self.call("eth_getBlockByNumber", [block_id, full_tx])

    def get_transaction(self, tx_hash: str) -> Optional[dict]:
        return self.call("eth_getTransactionByHash", [tx_hash])

    def get_transaction_receipt(self, tx_hash: str) -> Optional[dict]:
        return self.call("eth_getTransactionReceipt", [tx_hash])

    def get_gas_price(self) -> int:
        return int(self.call("eth_gasPrice"), 16)

    def get_fee_history(self, block_count: int = 10, newest: str = "latest") -> dict:
        return self.call("eth_feeHistory", [hex(block_count), newest, [25, 50, 75]])

    def get_pending_transactions_raw(self) -> list[str]:
        """Get list of pending tx hashes from txpool (not all nodes support this)."""
        try:
            result = self.call("txpool_content")
            if result and "pending" in result:
                hashes = []
                for addr_txs in result["pending"].values():
                    for tx_data in addr_txs.values():
                        if "hash" in tx_data:
                            hashes.append(tx_data["hash"])
                return hashes
        except (RPCError, Exception):
            pass
        return []

    def get_block_tx_count(self, block_id: str | int) -> int:
        if isinstance(block_id, int):
            block_id = hex(block_id)
        result = self.call("eth_getBlockTransactionCountByNumber", [block_id])
        return int(result, 16) if result else 0


class MempoolSubscriber:
    """WebSocket subscriber for pending transactions."""

    def __init__(self, ws_url: str):
        self.ws_url = ws_url
        self._req_id = 0

    async def subscribe_pending(self, callback, duration_sec: int = 60):
        """Subscribe to newPendingTransactions and call callback with tx hashes."""
        async with websockets.connect(self.ws_url, ping_interval=20) as ws:
            self._req_id += 1
            sub_msg = json.dumps({
                "jsonrpc": "2.0",
                "id": self._req_id,
                "method": "eth_subscribe",
                "params": ["newPendingTransactions"]
            })
            await ws.send(sub_msg)
            sub_resp = json.loads(await ws.recv())
            if "error" in sub_resp:
                raise RPCError(sub_resp["error"]["code"], sub_resp["error"]["message"])

            start = time.time()
            while time.time() - start < duration_sec:
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=5.0)
                    data = json.loads(msg)
                    if "params" in data and "result" in data["params"]:
                        tx_hash = data["params"]["result"]
                        await callback(tx_hash)
                except asyncio.TimeoutError:
                    continue
                except Exception:
                    break

    async def subscribe_new_blocks(self, callback, duration_sec: int = 60):
        """Subscribe to newHeads for block monitoring."""
        async with websockets.connect(self.ws_url, ping_interval=20) as ws:
            self._req_id += 1
            sub_msg = json.dumps({
                "jsonrpc": "2.0",
                "id": self._req_id,
                "method": "eth_subscribe",
                "params": ["newHeads"]
            })
            await ws.send(sub_msg)
            sub_resp = json.loads(await ws.recv())
            if "error" in sub_resp:
                raise RPCError(sub_resp["error"]["code"], sub_resp["error"]["message"])

            start = time.time()
            while time.time() - start < duration_sec:
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=5.0)
                    data = json.loads(msg)
                    if "params" in data and "result" in data["params"]:
                        header = data["params"]["result"]
                        await callback(header)
                except asyncio.TimeoutError:
                    continue
                except Exception:
                    break
