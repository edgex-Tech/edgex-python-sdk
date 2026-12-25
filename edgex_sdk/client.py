import time
from typing import Dict, Any, List, Optional, Sequence, Union
from decimal import Decimal, ROUND_CEILING

from .internal.async_client import AsyncClient
from .internal.auth import DEFAULT_HEADER_KEY
from .account.client import Client as AccountClient
from .funding.client import Client as FundingClient
from .metadata.client import Client as MetadataClient
from .order.client import Client as OrderClient
from .quote.client import Client as QuoteClient, GetOrderBookDepthParams
from .transfer.client import Client as TransferClient
from .unified_asset.client import Client as UnifiedAssetClient
from .order.types import (
    AmendOrderParams,
    ChaseOrderParams,
    CreateOrderParams,
    CancelOrderParams,
    GetActiveOrderParams,
    OrderFillTransactionParams,
    OrderType,
    OrderSide,
)
from .account.client import SetMarginModeParams


class Client:
    """Main EdgeX SDK client (v2 only)."""

    def __init__(
        self,
        base_url: str,
        account_id: int,
        asset_base_url: str = "",
        api_key: str = "",
        api_passphrase: str = "",
        api_secret: str = "",
        trading_private_key: str = "",
        wallet_private_key: str = "",
        trading_address: str = "",
        wallet_address: str = "",
        authorized_signers: Optional[Sequence[str]] = None,
        auth_header_key: str = DEFAULT_HEADER_KEY,
        timeout: float = 30.0,
    ):
        self.async_client = AsyncClient(
            base_url=base_url,
            account_id=int(account_id),
            asset_base_url=asset_base_url,
            api_key=api_key,
            api_passphrase=api_passphrase,
            api_secret=api_secret,
            trading_private_key=trading_private_key,
            wallet_private_key=wallet_private_key,
            trading_address=trading_address,
            wallet_address=wallet_address,
            auth_header_key=auth_header_key,
            timeout=timeout,
        )

        self.metadata = MetadataClient(self.async_client)
        self.account = AccountClient(self.async_client)
        self.order = OrderClient(self.async_client)
        if authorized_signers:
            self.set_authorized_signers(authorized_signers)
        self.quote = QuoteClient(self.async_client)
        self.funding = FundingClient(self.async_client)
        self.transfer = TransferClient(self.async_client)
        self.unified_asset = UnifiedAssetClient(self.async_client)

        self._metadata_cache = None
        self._metadata_cache_time = 0.0
        self._metadata_cache_ttl = 3600.0

    async def __aenter__(self):
        await self.async_client._ensure_session()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()

    async def close(self):
        await self.async_client.close()

    async def get_metadata(self) -> Dict[str, Any]:
        now = time.time()
        if self._metadata_cache and (now - self._metadata_cache_time) < self._metadata_cache_ttl:
            return self._metadata_cache
        self._metadata_cache = await self.metadata.get_metadata()
        self._metadata_cache_time = now
        return self._metadata_cache

    async def get_server_time(self) -> Dict[str, Any]:
        return await self.metadata.get_server_time()

    async def create_order(self, params: CreateOrderParams) -> Dict[str, Any]:
        metadata = await self.get_metadata()
        if not metadata:
            raise ValueError("failed to get metadata")

        l2_price = params.price
        if params.type in (
            OrderType.MARKET,
            OrderType.STOP_MARKET,
            OrderType.TAKE_PROFIT_MARKET,
        ):
            price = await self._get_market_order_price(params.contract_id, params.side)
            if price is None:
                raise ValueError("failed to get market order price")
            l2_price = price
            params.price = "0"

        l2_price_decimal = Decimal(l2_price)
        return await self.order.create_order(params, metadata.get("data", {}), l2_price_decimal)

    async def create_limit_order(
        self,
        contract_id: str,
        size: str,
        price: str,
        side: OrderSide,
        time_in_force: str = "",
        client_order_id: str = "",
        expire_time: int = 0,
        reduce_only: bool = False,
    ) -> Dict[str, Any]:
        return await self.create_order(
            CreateOrderParams(
                contract_id=contract_id,
                price=price,
                size=size,
                type=OrderType.LIMIT,
                side=side,
                time_in_force=time_in_force,
                client_order_id=client_order_id,
                expire_time=expire_time,
                reduce_only=reduce_only,
            )
        )

    async def create_market_order(
        self,
        contract_id: str,
        size: str,
        side: OrderSide,
        client_order_id: str = "",
        expire_time: int = 0,
        reduce_only: bool = False,
    ) -> Dict[str, Any]:
        return await self.create_order(
            CreateOrderParams(
                contract_id=contract_id,
                price="0",
                size=size,
                type=OrderType.MARKET,
                side=side,
                client_order_id=client_order_id,
                expire_time=expire_time,
                reduce_only=reduce_only,
            )
        )

    async def create_transfer_out(self, params) -> Dict[str, Any]:
        metadata = await self.get_metadata()
        if not metadata:
            raise ValueError("failed to get metadata")
        return await self.transfer.create_transfer_out(params, metadata.get("data", {}))

    async def create_withdraw(self, params) -> Dict[str, Any]:
        return await self.unified_asset.create_withdraw(params)

    async def get_spot_deposit_data(self, params) -> Dict[str, Any]:
        return await self.unified_asset.get_spot_deposit_data(params)

    async def create_normal_withdrawal(self, params) -> Dict[str, Any]:
        return await self.create_withdraw(params)

    async def cancel_order(self, params: CancelOrderParams) -> Dict[str, Any]:
        return await self.order.cancel_order(params)

    def set_authorized_signers(self, signers: Sequence[str]) -> None:
        """Configure additional authorized EVM signer addresses for zero-trust ``orderHash`` verification."""
        if hasattr(self.order, "set_authorized_signers"):
            self.order.set_authorized_signers(signers)

    async def _ensure_order_context(
        self,
        order_id: str,
        *,
        need_contract: bool = False,
        need_side: bool = False,
        need_price: bool = False,
        need_size: bool = False,
        need_hash: bool = False,
    ) -> Dict[str, str]:
        """Return cached order fields, fetching ``getOrderById`` once only if required fields are missing."""
        cached = self.order.get_cached_order(order_id) if hasattr(self.order, "get_cached_order") else {}

        def _missing(state: Dict[str, str]) -> bool:
            if need_contract and not state.get("contract_id"):
                return True
            if need_side and not state.get("side"):
                return True
            if need_hash and not state.get("order_hash"):
                has_raw = (
                    self.order.has_raw_order(order_id)
                    if hasattr(self.order, "has_raw_order")
                    else False
                )
                if not has_raw:
                    return True
            # Only fetch price/size if the order is unknown or known to be a LIMIT order.
            order_type = state.get("order_type", "")
            if order_type in ("", OrderType.LIMIT.value):
                if need_price and not state.get("price"):
                    return True
                if need_size and not state.get("size"):
                    return True
            return False

        if _missing(cached) and hasattr(self.order, "get_orders_by_id"):
            await self.order.get_orders_by_id([str(order_id)])
            cached = self.order.get_cached_order(order_id) if hasattr(self.order, "get_cached_order") else {}
        return cached

    async def _get_best_quote_price(self, contract_id: str, side: Union[OrderSide, str]) -> str:
        """Fetch top-of-book depth and return best bid (BUY) or best ask (SELL)."""
        side_val = side.value if hasattr(side, "value") else str(side).upper().strip()
        depth = await self.quote.get_order_book_depth(
            GetOrderBookDepthParams(contract_id=contract_id, limit=15)
        )
        entries = depth.get("data", []) if isinstance(depth, dict) else []
        if not entries:
            raise ValueError(f"failed to fetch order book depth for contract {contract_id}")
        book = entries[0]
        if side_val == OrderSide.BUY.value:
            levels = book.get("bids") or []
            if not levels or not levels[0].get("price"):
                raise ValueError(f"no best bid available in order book depth for contract {contract_id}")
            return str(levels[0]["price"])
        if side_val == OrderSide.SELL.value:
            levels = book.get("asks") or []
            if not levels or not levels[0].get("price"):
                raise ValueError(f"no best ask available in order book depth for contract {contract_id}")
            return str(levels[0]["price"])
        raise ValueError(f"invalid order side: {side}")

    async def amend_order(self, params: AmendOrderParams) -> Dict[str, Any]:
        """Amend an active order's price, size, or trigger parameters.

        Automatically loads cached exchange metadata, resolves omitted
        ``contract_id`` and ``l2_order_hash`` (and omitted ``price`` or ``size``
        for resting ``LIMIT`` orders) from the local order cache — falling back
        to a single ``getOrderById`` lookup only on cache miss — signs the
        EIP-712 ``AmendOrderParams`` payload with the trading key, and submits
        the request.

        Args:
            params: Order amendment parameters.

        Returns:
            API response containing the ``OrderAmendment`` record.
        """
        is_conditional = bool(params.trigger_price or params.trigger_price_type)
        need_contract = not (params.contract_id or "").strip()
        need_price = not is_conditional and not (params.price or "").strip()
        need_size = not is_conditional and not (params.size or "").strip()
        need_hash = not (params.l2_order_hash or "").strip()

        resolved = params
        if need_contract or need_price or need_size or need_hash:
            cached = await self._ensure_order_context(
                params.order_id,
                need_contract=need_contract,
                need_price=need_price,
                need_size=need_size,
                need_hash=need_hash,
            )
            contract_id = (params.contract_id or "").strip() or cached.get("contract_id", "")
            price = (params.price or "").strip()
            size = (params.size or "").strip()
            if not is_conditional and cached.get("order_type") == OrderType.LIMIT.value:
                if not price:
                    price = cached.get("price", "")
                if not size:
                    size = cached.get("size", "")
            resolved = AmendOrderParams(
                contract_id=contract_id,
                order_id=params.order_id,
                size=size,
                price=price,
                trigger_price=params.trigger_price,
                trigger_price_type=params.trigger_price_type,
                client_request_id=params.client_request_id,
                l2_expire_time=params.l2_expire_time,
                l2_order_hash=params.l2_order_hash,
            )

        metadata = await self.get_metadata()
        if not metadata:
            raise ValueError("failed to get metadata")
        return await self.order.amend_order(resolved, metadata.get("data", {}))

    async def amend_limit_order(
        self,
        order_id: str,
        price: str = "",
        size: str = "",
        contract_id: str = "",
        client_request_id: str = "",
        l2_expire_time: int = 0,
        l2_order_hash: str = "",
    ) -> Dict[str, Any]:
        """Convenience wrapper to amend a resting limit order's price and/or size.

        You may pass only ``price`` (keeping the current size), only ``size``
        (keeping the current price), or both. ``contract_id`` and
        ``l2_order_hash`` are resolved automatically from the SDK cache (or a
        single ``getOrderById`` lookup on cache miss).

        Args:
            order_id: Exchange order ID to amend.
            price: Optional new target limit price aligned to the contract tick size.
            size: Optional new target total order size (must exceed filled size).
            contract_id: Optional numeric contract ID; auto-resolved if empty.
            client_request_id: Optional idempotency key; auto-generated if empty.
            l2_expire_time: Optional signature expiration timestamp in ms.
            l2_order_hash: Optional 32-byte hex order hash; auto-filled when omitted.

        Returns:
            API response containing the ``OrderAmendment`` record.
        """
        if not (price or "").strip() and not (size or "").strip():
            raise ValueError("at least one of price or size must be provided")
        return await self.amend_order(
            AmendOrderParams(
                contract_id=contract_id,
                order_id=order_id,
                price=price,
                size=size,
                client_request_id=client_request_id,
                l2_expire_time=l2_expire_time,
                l2_order_hash=l2_order_hash,
            )
        )

    async def chase_order(
        self,
        params: Union[ChaseOrderParams, str],
        *,
        contract_id: str = "",
        l2_price_bound: str = "",
        side: Union[OrderSide, str] = "",
        best_price: str = "",
        price_bound_ratio: str = "",
        client_request_id: str = "",
        l2_expire_time: int = 0,
        l2_order_hash: str = "",
    ) -> Dict[str, Any]:
        """Chase an active limit order to the current same-side best quote.

        Accepts either a :class:`ChaseOrderParams` object or a plain
        ``order_id`` string:

        - **One-liner**: ``await client.chase_order(order_id)`` automatically
          resolves ``contract_id``, ``side``, and ``l2_order_hash`` from the
          local cache (falling back to ``getOrderById`` on cache miss), fetches
          the live best bid/ask from order book depth, computes a tick-aligned
          ``l2_price_bound`` using contract metadata, signs, and submits.
        - **Single-RTT fast path**: pass ``ChaseOrderParams(contract_id=...,
          order_id=..., l2_price_bound=...)`` or ``side`` + ``best_price`` to
          skip all extra lookups.

        Returns:
            API response containing the ``OrderAmendment`` record.
        """
        if isinstance(params, str):
            chase_params = ChaseOrderParams(
                contract_id=contract_id,
                order_id=params,
                l2_price_bound=l2_price_bound,
                side=side,
                best_price=best_price,
                price_bound_ratio=price_bound_ratio,
                client_request_id=client_request_id,
                l2_expire_time=l2_expire_time,
                l2_order_hash=l2_order_hash,
            )
        else:
            chase_params = params

        has_bound = bool((chase_params.l2_price_bound or "").strip())
        need_contract = not (chase_params.contract_id or "").strip()
        need_side = not has_bound and not chase_params.side
        need_hash = not (chase_params.l2_order_hash or "").strip()

        resolved_contract_id = (chase_params.contract_id or "").strip()
        resolved_side = chase_params.side
        resolved_best_price = (chase_params.best_price or "").strip()

        if need_contract or need_side or need_hash:
            cached = await self._ensure_order_context(
                chase_params.order_id,
                need_contract=need_contract,
                need_side=need_side,
                need_hash=need_hash,
            )
            if not resolved_contract_id:
                resolved_contract_id = cached.get("contract_id", "")
            if not resolved_side and cached.get("side"):
                resolved_side = cached["side"]

        if not has_bound and not resolved_best_price:
            if not resolved_contract_id:
                raise ValueError("contract_id is required")
            if not resolved_side:
                raise ValueError("order side is required to auto-calculate l2_price_bound")
            resolved_best_price = await self._get_best_quote_price(
                resolved_contract_id, resolved_side
            )

        resolved = ChaseOrderParams(
            contract_id=resolved_contract_id,
            order_id=chase_params.order_id,
            l2_price_bound=chase_params.l2_price_bound,
            side=resolved_side,
            best_price=resolved_best_price,
            price_bound_ratio=chase_params.price_bound_ratio,
            client_request_id=chase_params.client_request_id,
            l2_expire_time=chase_params.l2_expire_time,
            l2_order_hash=chase_params.l2_order_hash,
        )

        metadata = await self.get_metadata()
        if not metadata:
            raise ValueError("failed to get metadata")
        return await self.order.chase_order(resolved, metadata.get("data", {}))

    async def get_order_amendment_by_client_order_id(
        self, client_request_id_list: List[str]
    ) -> Dict[str, Any]:
        """Query order amend/chase records by client request IDs.

        Args:
            client_request_id_list: List of ``clientRequestId`` values from
                previous ``amend_order`` or ``chase_order`` calls.

        Returns:
            API response containing a list of matching ``OrderAmendment`` records.
        """
        return await self.order.get_order_amendment_by_client_order_id(client_request_id_list)

    async def get_orders_by_id(self, order_id_list: List[str]) -> Dict[str, Any]:
        """Retrieve orders by exchange order IDs (also refreshes local order cache)."""
        return await self.order.get_orders_by_id(order_id_list)

    async def get_orders_by_client_order_id(self, client_order_id_list: List[str]) -> Dict[str, Any]:
        """Retrieve orders by client order IDs (also refreshes local order cache)."""
        return await self.order.get_orders_by_client_order_id(client_order_id_list)

    async def get_active_orders(self, params: GetActiveOrderParams) -> Dict[str, Any]:
        return await self.order.get_active_orders(params)

    async def get_order_fill_transactions(self, params: OrderFillTransactionParams) -> Dict[str, Any]:
        return await self.order.get_order_fill_transactions(params)

    async def get_account_asset(self) -> Dict[str, Any]:
        return await self.account.get_account_asset()

    async def get_account_positions(self) -> Dict[str, Any]:
        return await self.account.get_account_positions()

    async def set_margin_mode(self, params: SetMarginModeParams) -> Dict[str, Any]:
        metadata = await self.get_metadata()
        if not metadata:
            raise ValueError("failed to get metadata")
        return await self.account.set_margin_mode(params, metadata.get("data", {}))

    async def get_24_hour_quote(self, contract_id: str) -> Dict[str, Any]:
        return await self.quote.get_24_hour_quote(contract_id)

    async def get_max_order_size(self, contract_id: str, price: Decimal) -> Dict[str, Any]:
        return await self.order.get_max_order_size(contract_id, float(price))

    async def _get_market_order_price(self, contract_id: str, side: OrderSide) -> Optional[str]:
        metadata = await self.get_metadata()
        if not metadata:
            raise ValueError("failed to get metadata")

        contract = None
        for c in metadata.get("data", {}).get("contractList", []):
            if c.get("contractId") == contract_id:
                contract = c
                break
        if not contract:
            raise ValueError(f"contract not found: {contract_id}")

        tick_size = Decimal(contract.get("tickSize", "0"))
        if tick_size <= 0:
            raise ValueError(f"tick size must be positive: {tick_size}")

        if side == OrderSide.BUY:
            quote = await self.get_24_hour_quote(contract_id)
            quote_data = quote.get("data", []) if quote else []
            if not quote_data:
                return None
            oracle_price = Decimal(quote_data[0].get("oraclePrice", "0"))
            if oracle_price <= 0:
                raise ValueError(f"oracle price must be positive: {oracle_price}")
            price = (
                (oracle_price * Decimal("10") / tick_size)
                .to_integral_value(rounding=ROUND_CEILING)
                * tick_size
            )
            return format(price, "f")
        if side == OrderSide.SELL:
            return format(tick_size, "f")
        raise ValueError(f"invalid order side: {side}")
