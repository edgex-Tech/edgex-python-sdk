# EdgeX Python SDK Examples

This directory contains examples demonstrating how to use the EdgeX Python SDK.

## Prerequisites

Before running the examples, make sure you have installed the EdgeX Python SDK:

```bash
pip install edgex-python-sdk
```

Or, if you're working with the source code:

```bash
cd edgex-python-sdk
pip install -e .
```

## Check the CCTP fast transfer fee without a wallet

This example estimates the fee for moving 100 USDC from Edge Mainnet to Ethereum
Mainnet. It only reads Circle's public fee schedule. You can skip the environment
variables below and the optional `bridge` dependencies.

```python
import asyncio
from decimal import Decimal

from edgex_sdk.cctp import CCTPBridgeClient

amount_raw = 100_000_000  # 100 USDC
fee_raw = asyncio.run(CCTPBridgeClient().quote_fast_fee(amount_raw))
print(f"CCTP fast transfer fee: {Decimal(fee_raw) / 1_000_000:.6f} USDC")
```

Both amounts use millionths of a USDC. The estimate excludes network gas.

## Environment Variables

The examples use the following environment variables:

- `EDGEX_BASE_URL`: Base URL for standard HTTP API endpoints (e.g., "https://edgex-prod-v2.edgex.exchange")
- `EDGEX_ASSET_BASE_URL`: Base URL for unified-asset endpoints (e.g., "https://spot.edgex.exchange")
- `EDGEX_WS_URL`: Base URL for WebSocket endpoints (e.g., "wss://edgex-quote-prod-v2.edgex.exchange")
- `EDGEX_ACCOUNT_ID`: Your account ID
- `EDGEX_TRADING_PRIVATE_KEY`: Your trading private key

You can set these variables in your environment or create a `.env` file in the examples directory:

```
EDGEX_BASE_URL=https://edgex-prod-v2.edgex.exchange
EDGEX_ASSET_BASE_URL=https://spot.edgex.exchange
EDGEX_WS_URL=wss://edgex-quote-prod-v2.edgex.exchange
EDGEX_ACCOUNT_ID=12345
EDGEX_TRADING_PRIVATE_KEY=your-trading-private-key
```

## Examples

### Basic Usage

The `basic_usage.py` example demonstrates the basic functionality of the SDK:

- Creating a client
- Getting server time and metadata
- Getting account assets and positions
- Getting market data (K-lines, order book depth)
- Creating orders (commented out to avoid actual order creation)
- Using WebSockets for real-time data

To run the example:

```bash
python basic_usage.py
```

### Advanced Usage

The `advanced_usage.py` example demonstrates more advanced features of the SDK:

- Order management (creating and canceling orders)
- WebSocket integration with proper handlers
- Error handling
- Pagination
- Using a trader class to encapsulate functionality

To run the example:

```bash
python advanced_usage.py
```

### Amend and Chase Orders

The `amend_and_chase_order.py` example demonstrates order amendment and chase flows:

- Creating a resting limit order (with automatic local `orderHash` caching)
- Amending price and size in place with `amend_limit_order`
- Chasing an order to the best quote with automatic tick-aligned `l2_price_bound` calculation
- Querying amendment records via `get_order_amendment_by_client_order_id`

To run the example:

```bash
python amend_and_chase_order.py
```

### Market Maker Withdraw + CCTP Bridge

The `mm_withdraw_bridge.py` example uses the current unified-asset withdrawal flow:

```text
getFeeByAssetFlow -> getEIP712Data -> submitAssetFlow
```

It also demonstrates Edge Mainnet -> Ethereum Mainnet USDC bridging via Circle CCTP V2 and manual Iris attestation claim.

Install bridge dependencies before running on-chain bridge actions:

```bash
pip install -e ".[bridge]"
python mm_withdraw_bridge.py
```

## Contract IDs

EdgeX uses numeric contract IDs instead of symbol-based identifiers. Here are some common contract mappings:

| Contract ID | Symbol        | Tick Size |
|-------------|---------------|-----------|
| 10000001    | BTCUSDT       | 0.1       |
| 10000002    | ETHUSDT       | 0.01      |
| 10000003    | SOLUSDT       | 0.01      |
| 10000004    | BNBUSDT       | 0.01      |

To get the complete list of available contracts:

```python
metadata = await client.get_metadata()
contracts = metadata.get("data", {}).get("contractList", [])
for contract in contracts:
    print(f"ID: {contract['contractId']} - {contract['contractName']}")
```

## Notes

- The examples include order creation code that is commented out to avoid creating actual orders. Uncomment this code if you want to create real orders.
- The WebSocket examples will run for a short time and then disconnect. Adjust the sleep time if you want to receive more updates.
- The examples use asyncio for asynchronous operations. Make sure you're using Python 3.7 or later.
- All examples use numeric contract IDs (e.g., "10000001" for BTCUSDT) as required by the EdgeX API.
- For order book depth queries, valid limit values are 15 or 200.

## Customization

Feel free to modify the examples to suit your needs. Some ideas:

- Implement a trading strategy
- Add more error handling
- Implement a command-line interface
- Create a web interface using a framework like Flask or FastAPI
- Add logging to a file
- Add more sophisticated order management

## Troubleshooting

If you encounter issues:

1. Check that your environment variables are set correctly
2. Verify that you have the latest version of the SDK
3. Check the EdgeX API documentation for any changes
4. Look for error messages in the console output
5. Try with a smaller subset of functionality to isolate the issue
