"""
Amend and chase order example for the EdgeX Python SDK.

This example demonstrates the streamlined order amendment workflow:
1. Create a resting BUY limit order safely below the current best bid.
2. Amend only its price with ``amend_limit_order(order_id, price=...)`` (the SDK
   automatically reuses the cached contract ID, size, and orderHash).
3. Amend only its size with ``amend_limit_order(order_id, size=...)`` (reusing
   the updated price automatically).
4. Chase the order to the current best bid in one line with
   ``chase_order(order_id)`` (auto-resolving contract, side, orderHash, live
   top-of-book quote, and tick-aligned ``l2_price_bound``).
5. Query the amendment records by their returned ``clientRequestId`` values.
6. Cancel the order in a ``finally`` block so no stray order is left open.

Required environment variables:
    EDGEX_ACCOUNT_ID           - Numeric account ID
    EDGEX_API_KEY              - API key
    EDGEX_API_SECRET           - API secret
    EDGEX_API_PASSPHRASE       - API passphrase
    EDGEX_TRADING_PRIVATE_KEY  - Trading signer private key (hex)

Optional environment variables:
    EDGEX_BASE_URL             - API base URL (default: https://edgex-prod-v2.edgex.exchange)
    EDGEX_CONTRACT_ID          - Contract ID (default: 10000002)
"""

import asyncio
import os
from decimal import Decimal, ROUND_FLOOR

from edgex_sdk import (
    CancelOrderParams,
    Client,
    GetOrderBookDepthParams,
    OrderSide,
)


def _align_down(value: Decimal, tick: Decimal) -> str:
    aligned = (value / tick).to_integral_value(rounding=ROUND_FLOOR) * tick
    return format(aligned.normalize(), "f")


async def main() -> None:
    base_url = os.getenv("EDGEX_BASE_URL", "https://edgex-prod-v2.edgex.exchange")
    account_id = int(os.environ["EDGEX_ACCOUNT_ID"])
    contract_id = os.getenv("EDGEX_CONTRACT_ID", "10000002")

    async with Client(
        base_url=base_url,
        account_id=account_id,
        api_key=os.environ["EDGEX_API_KEY"],
        api_secret=os.environ["EDGEX_API_SECRET"],
        api_passphrase=os.environ["EDGEX_API_PASSPHRASE"],
        trading_private_key=os.environ["EDGEX_TRADING_PRIVATE_KEY"],
    ) as client:
        # Load metadata to pick valid initial price and order sizes for this demo.
        metadata = await client.get_metadata()
        contracts = metadata.get("data", {}).get("contractList", [])
        contract = next(c for c in contracts if c.get("contractId") == contract_id)
        tick_size = Decimal(contract["tickSize"])
        step_size = Decimal(contract["stepSize"])
        min_size = Decimal(contract["minOrderSize"])

        depth = await client.quote.get_order_book_depth(
            GetOrderBookDepthParams(contract_id=contract_id, limit=15)
        )
        best_bid = Decimal(depth["data"][0]["bids"][0]["price"])

        initial_price = _align_down(best_bid * Decimal("0.90"), tick_size)
        amended_price = _align_down(best_bid * Decimal("0.92"), tick_size)
        initial_size = format(min_size.normalize(), "f")
        amended_size = format((min_size + step_size).normalize(), "f")

        order_id = ""
        try:
            # 1. Place a resting limit order.
            created = await client.create_limit_order(
                contract_id=contract_id,
                size=initial_size,
                price=initial_price,
                side=OrderSide.BUY,
            )
            order_id = created["data"]["orderId"]
            print(f"Created order {order_id} @ {initial_price} x {initial_size}")

            # 2. Price-only amend (0 extra lookups; reuses cached size & orderHash).
            amend_price_resp = await client.amend_limit_order(
                order_id, price=amended_price
            )
            print(f"Price amend response: {amend_price_resp}")

            # 3. Size-only amend (0 extra lookups; reuses updated price & orderHash).
            amend_size_resp = await client.amend_limit_order(
                order_id, size=amended_size
            )
            print(f"Size amend response: {amend_size_resp}")

            # 4. One-line chase to the current best bid.
            chase_resp = await client.chase_order(order_id)
            print(f"Chase response: {chase_resp}")

            # 5. Query all amendment / chase records by their clientRequestIds.
            records = await client.get_order_amendment_by_client_order_id([
                amend_price_resp["data"]["clientRequestId"],
                amend_size_resp["data"]["clientRequestId"],
                chase_resp["data"]["clientRequestId"],
            ])
            print(f"Amendment records: {records}")
        finally:
            if order_id:
                cancel_resp = await client.cancel_order(
                    CancelOrderParams(order_id=order_id)
                )
                print(f"Cancelled order {order_id}: {cancel_resp}")


if __name__ == "__main__":
    asyncio.run(main())
