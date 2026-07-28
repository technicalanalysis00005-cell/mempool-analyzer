"""Configuration and constants."""

import os

# Public RPC endpoints (no API key required)
ETH_HTTP_RPC = os.getenv("ETH_HTTP_RPC", "https://ethereum-rpc.publicnode.com")
ETH_WS_RPC = os.getenv("ETH_WS_RPC", "wss://ethereum-rpc.publicnode.com")

# Thresholds
LARGE_VALUE_ETH = float(os.getenv("LARGE_VALUE_ETH", "10.0"))
HIGH_GAS_MULTIPLIER = float(os.getenv("HIGH_GAS_MULTIPLIER", "2.0"))
SANDWICH_WINDOW_SEC = int(os.getenv("SANDWICH_WINDOW_SEC", "12"))

# Known DEX routers for MEV detection
KNOWN_ROUTERS = {
    "0x7a250d5630b4cf539739df2c5dacb4c659f2488d": "Uniswap V2 Router",
    "0xe592427a0aece92de3edee1f18e0157c05861564": "Uniswap V3 Router",
    "0x68b3465833fb72a70ecdf485e0e4c7bd8665fc45": "Uniswap V3 Router 02",
    "0xef1c6e67703c7bd7107eed8303fbe6ec2554bf6b": "Uniswap Universal Router",
    "0x1111111254fb6c44bac0bed2854e76f90643097d": "1inch Router V4",
    "0xdef1c0ded9bec7f1a1670819833240f027b25eff": "0x Exchange Proxy",
    "0xd9e1ce17f2641f24ae83637ab66a2cca9c378b9f": "SushiSwap Router",
    "0x881d40237659c251811cec9c364ef91dc08d300c": "MetaMask Swap Router",
}

# Known MEV bot addresses (well-known)
KNOWN_MEV_BOTS = {
    "0x000000000035b5e5ad9019092c665357240f594e": "Jaredfromsubway MEV Bot",
    "0x0000006933eb160252bb10cf72c0f571a9b15887": "MEV Bot",
    "0x000000000000084e91743124a982079c11438292": "MEV Bot",
}

# Flashbots Protect relay
FLASHBOTS_PROTECT = "0x9b9b419a3b6d1f4a5e3f0e1b2c3d4e5f6a7b8c9d"
