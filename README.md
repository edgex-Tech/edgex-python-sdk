# EdgeX Python SDK

A Python SDK for interacting with the EdgeX Exchange API. This SDK provides a comprehensive interface to the EdgeX API, allowing you to easily integrate EdgeX functionality into your Python applications.

## Branch Status

The `main` branch contains the current EdgeX V2 SDK. The legacy V1 SDK has moved to the `v1` branch and is deprecated. New integrations should use V2.

## Features

- **Complete API Coverage**: Access all EdgeX API endpoints
- **WebSocket Support**: Real-time data streaming
- **Async/Await**: Modern Python async interface
- **Type Hints**: Comprehensive type annotations for better IDE support
- **Error Handling**: Proper error handling and validation
- **Pagination**: Support for paginated API endpoints
- **Authentication**: Automatic request signing

## Installation

### From PyPI

```bash
pip install edgex-python-sdk
```

### Version Compatibility

`edgex-python-sdk` on PyPI has two incompatible API generations:

- `<= 0.3.0`: contract v1 API SDK
- `>= 2.0.0`: contract v2 API SDK

These two generations are not backward compatible. Please choose the package version based on the API generation you are integrating with.

Examples:

```bash
# Contract v1 API SDK
pip install "edgex-python-sdk<=0.3.0"

# Contract v2 API SDK
pip install "edgex-python-sdk>=2.0.0"
```

### From Source

```bash
git clone https://github.com/edgex-Tech/edgex-python-sdk.git
cd edgex-python-sdk
pip install -e .
```

### Using Requirements Files

For production use:
```bash
pip install -r requirements.txt
```

For development (includes testing and linting tools):
```bash
pip install -r requirements-dev.txt
```

### Virtual Environment (Recommended)

It's recommended to use a virtual environment:

```bash
# Create virtual environment
python3 -m venv venv

# Activate virtual environment
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Or install in development mode
pip install -e .
```

## Quick Start

```python
import asyncio
import os
from edgex_sdk import Client, OrderSide

async def main():
    # Create a new client
    client = Client(
        base_url="https://edgex-prod-v2.edgex.exchange",
        asset_base_url="https://spot.edgex.exchange",
        account_id=12345,  # Your account ID
        trading_private_key="your-trading-private-key"  # Your trading private key
    )

    # Get server time
    server_time = await client.get_server_time()
    print(f"Server Time: {server_time}")

    # Get exchange metadata
    metadata = await client.get_metadata()
    print(f"Available contracts: {len(metadata.get('data', {}).get('contractList', []))}")

    # Get account assets
    assets = await client.get_account_asset()
    print(f"Account Assets: {assets}")

    # Get account positions
    positions = await client.get_account_positions()
    print(f"Account Positions: {positions}")

    # Get 24-hour market data for BNB2USDT (contract ID: 10000004)
    quote = await client.get_24_hour_quote("10000004")
    print(f"BNB2USDT Price: {quote}")

    # Create a limit order (uncomment to place real order)
    # order = await client.create_limit_order(
    #     contract_id="10000004",  # BNB2USDT
    #     size="0.01",
    #     price="600.00",
    #     side=OrderSide.BUY
    # )
    # print(f"Order created: {order}")

# Run the async function
asyncio.run(main())
```

## Architecture

The SDK is organized into modules that correspond to the EdgeX API structure:

```
edgex_sdk/
├── __init__.py
├── client.py           # Main client
├── account/            # Account API
├── funding/            # Funding API
├── internal/           # Internal utilities
├── metadata/           # Metadata API
├── order/              # Order API
├── quote/              # Quote API
├── transfer/           # Transfer API
├── unified_asset/      # Unified asset withdraw / transfer flows
├── cctp/               # Circle CCTP bridge helpers
└── ws/                 # WebSocket API
```

## Available APIs

The SDK currently supports the following API modules:

- **Account API**: Manage account positions, retrieve position transactions, and handle collateral transactions
  - Get account positions
  - Get position by contract ID
  - Get position transaction history
  - Get collateral transaction details
  - Update leverage settings

- **Unified Asset API**: Current market-maker withdrawal flow
  - Build Spot / Perp V2 withdraw attempts with raw token amounts
  - Get fee via `getFeeByAssetFlow`
  - Sign server-provided EIP-712 payloads
  - Submit flows through `submitAssetFlow`

- **CCTP Bridge Helpers**: Edge Mainnet USDC bridge support
  - Quote Circle CCTP fast-transfer fees
  - Build Edge `depositForBurn` bridge transactions
  - Fetch Iris V2 attestations
  - Build / submit Ethereum `receiveMessage` claim transactions

- **Funding API**: Manage funding operations and account balance
  - Handle funding transactions
  - Manage funding accounts
  - Get funding transaction history

- **Metadata API**: Access exchange system information
  - Get server time
  - Get exchange metadata (trading pairs, contracts, etc.)

- **Order API**: Comprehensive order management
  - Create, amend, chase, and cancel orders
  - Query order amendment records by client request ID
  - Get active orders
  - Get order fill transactions
  - Calculate maximum order sizes
  - Manage order history

- **Quote API**: Access market data and pricing
  - Get multi-contract K-line data
  - Get order book depth
  - Access real-time market quotes
  - Get 24-hour ticker data

- **Transfer API**: Handle asset transfers
  - Create transfer out orders
  - Get transfer records (in/out)
  - Check available withdrawal amounts
  - Manage transfer history

- **WebSocket API**: Real-time data streaming
  - Market data (tickers, K-lines, order book, trades)
  - Account updates
  - Order updates
  - Position updates

## WebSocket Support

The SDK provides a WebSocket manager for handling real-time data:

```python
import asyncio
from edgex_sdk import WebSocketManager

async def main():
    # Create a WebSocket manager
    ws_manager = WebSocketManager(
        base_url="wss://edgex-quote-prod-v2.edgex.exchange",
        account_id=12345,
        api_key="",
        api_passphrase="",
        api_secret=""
    )

    # Define message handlers
    def ticker_handler(message):
        print(f"Ticker Update: {message}")

    def kline_handler(message):
        print(f"K-line Update: {message}")

    # Connect to public WebSocket for market data
    ws_manager.connect_public()

    # Subscribe to real-time updates for BNB2USDT (contract ID: 10000004)
    ws_manager.subscribe_ticker("10000004", ticker_handler)
    ws_manager.subscribe_kline("10000004", "1m", kline_handler)

    # Connect to private WebSocket for account updates
    ws_manager.connect_private()

    # Wait for updates
    await asyncio.sleep(30)

    # Disconnect all connections
    ws_manager.disconnect_all()

asyncio.run(main())
```

## Signing

The v2 SDK uses different keys for different signing flows:

- `trading private key`: EIP-712 signing for order placement, order amendment and chase, and `setMarginMode`
- `wallet private key`: unified-asset withdrawal / transfer signing

Unified-asset withdrawals sign the EIP-712 payload returned by `getEIP712Data` and submit a `0x`-prefixed signature. There is no StarkEx signing adapter in the v2 path.

## Current Withdrawal Path

```python
from edgex_sdk import Client, CreateWithdrawParams

client = Client(
    base_url="https://edgex-prod-v2.edgex.exchange",
    asset_base_url="https://spot.edgex.exchange",
    account_id=12345,
    api_key="...",
    api_passphrase="...",
    api_secret="...",
    wallet_private_key="...",
)

result = await client.create_withdraw(CreateWithdrawParams(
    amount_raw="1000000",
    user_address="0xYourWallet",
    profile="mainnet-usdc",
))
```

Use `source="perpv2"` and the Perp V2 account ID in `source_account` to reuse the same unified-asset withdrawal path for Perp V2.

## Error Handling

The SDK provides proper error handling for API requests:

```python
import asyncio
from edgex_sdk import Client, OrderSide

async def main():
    client = Client(
        base_url="https://edgex-prod-v2.edgex.exchange",
        account_id=12345,
        trading_private_key="your-trading-private-key"
    )

    try:
        # Create a limit order for BNB2USDT
        order = await client.create_limit_order(
            contract_id="10000004",  # BNB2USDT
            size="0.01",
            price="600.00",
            side=OrderSide.BUY
        )
        print(f"Order created: {order}")

        # Cancel the order
        from edgex_sdk import CancelOrderParams
        cancel_params = CancelOrderParams(
            order_id=order.get("data", {}).get("orderId")
        )
        cancel_result = await client.cancel_order(cancel_params)
        print(f"Order cancelled: {cancel_result}")

    except ValueError as e:
        print(f"Failed to create/cancel order: {str(e)}")
    except Exception as e:
        print(f"Unexpected error: {str(e)}")

asyncio.run(main())
```

## Pagination

Many API endpoints support pagination:

```python
import asyncio
from edgex_sdk import Client, GetActiveOrderParams

async def main():
    client = Client(
        base_url="https://edgex-prod-v2.edgex.exchange",
        account_id=12345,
        trading_private_key="your-trading-private-key"
    )

    # Create pagination parameters
    params = GetActiveOrderParams(
        size="10",
        offset_data=""
    )

    # Get active orders
    orders = await client.get_active_orders(params)
    print(f"Active orders: {orders}")

    # Get next page if available
    if orders.get("data", {}).get("hasNext"):
        params.offset_data = orders.get("data", {}).get("offsetData")
        next_page = await client.get_active_orders(params)
        print(f"Next page: {next_page}")

asyncio.run(main())
```

## API Examples

### Market Data

#### Available Enums

**KlineType (K-line intervals):**
- `KlineType.MINUTE_1`, `KlineType.MINUTE_5`, `KlineType.MINUTE_15`, `KlineType.MINUTE_30`
- `KlineType.HOUR_1`, `KlineType.HOUR_2`, `KlineType.HOUR_4`, `KlineType.HOUR_6`, `KlineType.HOUR_8`, `KlineType.HOUR_12`
- `KlineType.DAY_1`, `KlineType.WEEK_1`, `KlineType.MONTH_1`

**PriceType (price types):**
- `PriceType.LAST_PRICE` (default) - Latest market price
- `PriceType.INDEX_PRICE` - Index price
- `PriceType.ORACLE_PRICE` - Oracle price
- `PriceType.ASK1_PRICE` - Best ask price
- `PriceType.BID1_PRICE` - Best bid price
- `PriceType.OPEN_INTEREST` - Open interest


```python
from edgex_sdk import Client, GetKLineParams, GetOrderBookDepthParams, KlineType, PriceType

# Get 24-hour market quotes for BNB2USDT (contract ID: 10000004)
quote = await client.get_24_hour_quote("10000004")
print(f"Current price: {quote}")

# Get K-line data for BTCUSDT (contract ID: 10000001)
kline_params = GetKLineParams(
    contract_id="10000001",  # BTCUSDT
    kline_type=KlineType.MINUTE_1,
    price_type=PriceType.LAST_PRICE,
    size=10
)

# With time filters (optional)
# kline_params = GetKLineParams(
#     contract_id="10000001",
#     kline_type=KlineType.HOUR_1,
#     price_type=PriceType.LAST_PRICE,
#     size=20,
#     filter_begin_kline_time_inclusive="1640995200000",  # Start timestamp
#     filter_end_kline_time_exclusive="1640998800000"     # End timestamp
# )


klines = await client.quote.get_k_line(kline_params)
print(f"K-lines: {klines}")

# Get order book depth for ETHUSDT (contract ID: 10000002)
depth_params = GetOrderBookDepthParams(
    contract_id="10000002",  # ETHUSDT
    limit=10
)
depth = await client.quote.get_order_book_depth(depth_params)
print(f"Order book: {depth}")
```

### Account Management

```python
# Get account assets
assets = await client.get_account_asset()
print(f"Account assets: {assets}")

# Get account positions
positions = await client.get_account_positions()
print(f"Positions: {positions}")

# Get position transactions
from edgex_sdk import GetPositionTransactionPageParams
tx_params = GetPositionTransactionPageParams(
    size="10",
    offset_data=""
)
transactions = await client.account.get_position_transaction_page(tx_params)
print(f"Transactions: {transactions}")
```

### Order Management

```python
from edgex_sdk import OrderSide, CreateOrderParams, CancelOrderParams

# Create a limit order for BNBUSDT
order = await client.create_limit_order(
    contract_id="10000004",  # BNBUSDT
    size="0.01",
    price="600.00",
    side=OrderSide.BUY
)
print(f"Order created: {order}")

# Get maximum order size for BNBUSDT
max_size = await client.get_max_order_size("10000004", 600.00)
print(f"Max order size: {max_size}")

# Cancel an order
cancel_params = CancelOrderParams(
    order_id=order.get("data", {}).get("orderId")
)
cancel_result = await client.cancel_order(cancel_params)
print(f"Order cancelled: {cancel_result}")
```

### Amend and Chase Orders

Active orders can be amended in place (`amend_limit_order` / `amend_order`) or chased to the current best quote (`chase_order`) in a single line. The SDK automatically handles EIP-712 `AmendOrderParams` signing, caches each order's `contract_id`, `side`, `price`, `size`, and `orderHash` locally (falling back to `getOrderById` on cache miss), and can fetch live top-of-book depth to compute a tick-aligned protection bound automatically.

```python
from edgex_sdk import CancelOrderParams, ChaseOrderParams, OrderSide

contract_id = "10000002"  # ETHUSDT

# 1. Place a resting limit order
order = await client.create_limit_order(
    contract_id=contract_id,
    size="0.10",
    price="2000.00",
    side=OrderSide.BUY,
)
order_id = order["data"]["orderId"]

# 2. Amend only price (SDK reuses cached contract_id, size, and orderHash automatically)
amend_res = await client.amend_limit_order(order_id, price="2010.00")
print(f"Amend result: {amend_res}")

# 3. Amend only size (SDK reuses the updated price "2010.00" automatically)
size_res = await client.amend_limit_order(order_id, size="0.15")
print(f"Size amend result: {size_res}")

# 4. Chase the order to the current best bid in one line
chase_res = await client.chase_order(order_id)
print(f"Chase result: {chase_res}")

# Latency-sensitive single-RTT alternative (zero extra lookups). l2_order_hash is only
# needed when this client did not create the order and has not verified its hash yet:
# chase_res = await client.chase_order(
#     ChaseOrderParams(
#         contract_id=contract_id,
#         order_id=order_id,
#         l2_price_bound="2500.00",
#         l2_order_hash="0x...",
#     )
# )

# 5. Query amendment / chase records using the server-returned clientRequestId values
amendments = await client.get_order_amendment_by_client_order_id([
    amend_res["data"]["clientRequestId"],
    size_res["data"]["clientRequestId"],
    chase_res["data"]["clientRequestId"],
])
print(f"Amendment records: {amendments}")

# 6. Cancel when done
await client.cancel_order(CancelOrderParams(order_id=order_id))
```

See [examples/amend_and_chase_order.py](examples/amend_and_chase_order.py) for a complete runnable script.

#### Orders created outside this client

An amendment or chase signs the order's creation `orderHash`. For orders created by the same client instance, the hash is already cached. For any other order (created on the web, in the app, with another API key, or before a restart), the SDK recomputes the hash from the queried order and accepts it only if the order's signature recovers to an authorized signer. It never uses the `orderHash` returned by the server.

By default, only the client's own trading signer and wallet address (when configured) are authorized. If your orders may be signed by other keys of the account, list their addresses:

```python
client = Client(
    # ... other parameters ...
    authorized_signers=["0xYourOtherSignerAddress"],
)

# Or update the list later:
client.set_authorized_signers(["0xYourOtherSignerAddress"])
```

- List only addresses you know belong to your account. Do not copy them from an order's `signer` field.
- If the hash cannot be verified, the SDK does not raise an error: it signs the amendment in the legacy format, without `orderHash`.
- When the client has neither the hash nor an earlier query result for the order, and `l2_order_hash` is omitted, the SDK first makes one `getOrderById` request, even if all other parameters are given. Pass `l2_order_hash` to avoid it.

### Contract IDs

EdgeX uses numeric contract IDs instead of symbol-based identifiers. Here are some common contract mappings:

| Contract ID | Symbol        | Tick Size |
|-------------|---------------|-----------|
| 10000001    | BTCUSDT       | 0.1       |
| 10000002    | ETHUSDT       | 0.01      |
| 10000003    | SOLUSDT       | 0.01      |

To get the complete list of available contracts:

```python
metadata = await client.get_metadata()
contracts = metadata.get("data", {}).get("contractList", [])
for contract in contracts:
    print(f"ID: {contract['contractId']} - {contract['contractName']}")
```

For more detailed examples, please refer to the [examples](examples) directory.

## Testing

The SDK includes comprehensive test coverage with multiple test suites:

### Unit Tests
```bash
# Run unit tests (no API credentials required)
python -m pytest tests/test_client.py tests/test_eip712_signing.py -v
```

### Public API Tests
```bash
# Run public endpoint tests (no authentication required)
python run_public_tests.py
```

### Mock Integration Tests
```bash
# Run mock tests (test structure without real API calls)
python run_mock_tests.py
```

### Full Integration Tests
```bash
# Run full integration tests (requires real API credentials)
python run_integration_tests.py
```

### All Tests
```bash
# Run all available tests
python run_tests.py
```

For more testing information, see [TESTING.md](TESTING.md).

## Environment Variables

For testing and development, you can set the following environment variables or create a `.env` file:

```bash
# API Configuration
EDGEX_BASE_URL=https://edgex-prod-v2.edgex.exchange
EDGEX_ASSET_BASE_URL=https://spot.edgex.exchange
EDGEX_WS_URL=wss://edgex-quote-prod-v2.edgex.exchange

# Account Credentials
EDGEX_ACCOUNT_ID=12345
EDGEX_TRADING_PRIVATE_KEY=your-trading-private-key
```

Then load them in your code:

```python
import os
from dotenv import load_dotenv
from edgex_sdk import Client

# Load environment variables from .env file
load_dotenv()

client = Client(
    base_url=os.getenv("EDGEX_BASE_URL"),
    asset_base_url=os.getenv("EDGEX_ASSET_BASE_URL"),
    account_id=int(os.getenv("EDGEX_ACCOUNT_ID")),
    trading_private_key=os.getenv("EDGEX_TRADING_PRIVATE_KEY")
)
```

## Documentation

For detailed API documentation, please refer to the [EdgeX API documentation](https://docs.edgex.exchange).

## Contributing

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/my-new-feature`)
3. Commit your changes (`git commit -am 'Add some feature'`)
4. Push to the branch (`git push origin feature/my-new-feature`)
5. Create a new Pull Request

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
