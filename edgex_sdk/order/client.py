from collections import OrderedDict
import re
import time
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR
from typing import Dict, Any, List, Optional, Sequence, Union

from ..internal.async_client import AsyncClient
from ..internal.eip712 import (
    AMEND_ORDER_PARAMS_TYPE,
    AMEND_ORDER_PARAMS_V1_TYPE,
    EIP712_DOMAIN_TYPE,
    ORDER_BASE_TYPE,
    LIMIT_ORDER_PARAMS_TYPE,
    build_eip712_domain,
    hash_typed_data,
    join_l2_signature_hex,
    keccak256_bytes,
    parse_bytes32,
    recover_typed_data_signer,
)
from .types import (
    AmendOrderParams,
    ChaseOrderParams,
    CreateOrderParams,
    CancelOrderParams,
    GetActiveOrderParams,
    OrderFillTransactionParams,
    GetHistoryOrderPageParams,
    TimeInForce,
    OrderType,
    OrderSide,
)


PRICE_TYPE_NUMBER = {
    "": 0,
    "UNKNOWN_PRICE_TYPE": 0,
    "ORACLE_PRICE": 1,
    "INDEX_PRICE": 2,
    "LAST_PRICE": 3,
    "ASK1_PRICE": 4,
    "BID1_PRICE": 5,
    "OPEN_INTEREST": 6,
    "MARK_PRICE": 7,
}

AMEND_OPERATION_AMEND = 1
AMEND_OPERATION_CHASE = 2


def calculate_chase_price_bound(
    side: Union[OrderSide, str],
    best_price: Union[Decimal, str],
    tick_size: Union[Decimal, str],
    ratio: Union[Decimal, str] = Decimal("0.05"),
) -> str:
    """Calculate a tick-aligned protection price bound for a chase order.

    For BUY orders, returns ``best_price * (1 + ratio)`` rounded down (floor)
    to ``tick_size``. For SELL orders, returns ``best_price * (1 - ratio)``
    rounded up (ceiling) to ``tick_size``.

    Args:
        side: Order side (``OrderSide.BUY``/``"BUY"`` or ``OrderSide.SELL``/``"SELL"``).
        best_price: Positive reference price (typically current best bid or best ask).
        tick_size: Positive contract price tick size from exchange metadata.
        ratio: Non-negative protection offset ratio (default ``"0.05"``, i.e. 5%).

    Returns:
        Plain decimal string representation of the tick-aligned price bound.
    """
    side_val = _enum_or_value(side)
    best = Decimal(str(best_price))
    tick = Decimal(str(tick_size))
    r = Decimal(str(ratio))
    if best <= 0:
        raise ValueError("best_price must be positive")
    if tick <= 0:
        raise ValueError("tick_size must be positive")
    if r < 0:
        raise ValueError("ratio must be non-negative")
    if side_val == OrderSide.BUY.value:
        raw = best * (Decimal("1") + r)
        bound = (raw / tick).to_integral_value(rounding=ROUND_FLOOR) * tick
    elif side_val == OrderSide.SELL.value:
        raw = best * (Decimal("1") - r)
        bound = (raw / tick).to_integral_value(rounding=ROUND_CEILING) * tick
    else:
        raise ValueError(f"invalid order side: {side}")
    return format(bound.normalize(), "f") if bound != 0 else "0"


def _scale_optional_decimal(value: str, resolution: Decimal) -> int:
    text = (value or "").strip()
    if not text:
        return 0
    return int(Decimal(text) * resolution)


def _parse_max_fee_rate(contract: Dict[str, Any]) -> Decimal:
    default_rate = Decimal("0.001")
    taker_rate = default_rate
    maker_rate = default_rate
    taker_str = (contract.get("defaultTakerFeeRate") or "").strip()
    if taker_str:
        taker_rate = Decimal(taker_str)
    maker_str = (contract.get("defaultMakerFeeRate") or "").strip()
    if maker_str:
        maker_rate = Decimal(maker_str)
    return max(taker_rate, maker_rate)


def _enum_or_value(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


def _serialize_open_tpsl(params: Any) -> Dict[str, Any]:
    if params is None:
        return {}
    if isinstance(params, dict):
        return params
    return {
        "side": _enum_or_value(params.side),
        "price": params.price,
        "size": params.size,
        "clientOrderId": params.client_order_id,
        "triggerPrice": params.trigger_price,
        "triggerPriceType": _enum_or_value(params.trigger_price_type),
        "expireTime": params.expire_time,
        "l2Nonce": params.l2_nonce,
        "l2Value": params.l2_value,
        "l2Size": params.l2_size,
        "l2LimitFee": params.l2_limit_fee,
        "l2ExpireTime": params.l2_expire_time,
        "l2Signature": params.l2_signature,
    }


ORDER_STATE_CACHE_MAX_SIZE = 10000
_HEX_ADDR_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


def _ordered_authorized_signers(signers: Sequence[str], hinted_signer: Any) -> List[str]:
    unique: List[str] = []
    seen: Dict[str, int] = {}
    for item in signers or ():
        addr = str(item or "").strip()
        if not _HEX_ADDR_RE.match(addr):
            continue
        lower = addr.lower()
        if lower in seen:
            continue
        seen[lower] = len(unique)
        unique.append(addr)
    hint_lower = str(hinted_signer or "").strip().lower()
    if not hint_lower or hint_lower not in seen:
        return unique
    idx = seen[hint_lower]
    if idx <= 0:
        return unique
    return [unique[idx], *unique[:idx], *unique[idx + 1:]]


def _parse_resolution_decimal(raw: Any, fallback_raw: Any = "") -> Optional[Decimal]:
    for candidate in (raw, fallback_raw):
        text = str(candidate or "").strip()
        if not text:
            continue
        try:
            if text.lower().startswith("0x"):
                return Decimal(int(text, 16))
            return Decimal(text)
        except (ValueError, InvalidOperation):
            continue
    return None


def _scale_non_neg_exact(raw: Any, resolution: Decimal) -> Optional[int]:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        dec = Decimal(text)
    except InvalidOperation:
        return None
    if dec < 0:
        return None
    scaled = dec * resolution
    if scaled != scaled.to_integral_value():
        return None
    return int(scaled)


def resolve_order_hash(
    order: Dict[str, Any],
    metadata: Dict[str, Any],
    account_id: Union[int, str],
    authorized_signers: Sequence[str],
) -> str:
    """Locally recompute and ``ecrecover``-verify the creation ``LimitOrderParams`` digest.

    Never trusts ``order["orderHash"]`` from the server. Supports both unamended
    orders (``l2Size``/``l2Value``/``l2LimitFee``) and amended orders (``initialL2``),
    and uses ``order["signer"]`` strictly as an ordering hint among ``authorized_signers``.
    """
    if not isinstance(order, dict) or not isinstance(metadata, dict):
        return ""
    candidates = _ordered_authorized_signers(authorized_signers, order.get("signer"))
    if not candidates:
        return ""
    try:
        sig_hex = join_l2_signature_hex(order.get("l2Signature"))
    except Exception:
        return ""

    try:
        contract, quote_coin = Client._resolve_contract_and_quote_coin(
            metadata, str(order.get("contractId") or "").strip()
        )
    except Exception:
        return ""

    contract_res = _parse_resolution_decimal(
        contract.get("resolution"), contract.get("starkExResolution")
    )
    quote_res = _parse_resolution_decimal(
        quote_coin.get("resolution"), quote_coin.get("starkExResolution")
    )
    if not contract_res or not quote_res:
        return ""

    nonce_str = str(order.get("l2Nonce") or "").strip()
    expire_str = str(order.get("expireTime") or "").strip()
    if not nonce_str.isdigit() or not expire_str.isdigit():
        return ""
    expire_ms = int(expire_str)
    if expire_ms <= 0:
        return ""

    global_data = metadata.get("global") or {}
    chain_id = str(global_data.get("nativeChainId") or global_data.get("chainId") or "").strip()
    verifying_contract = str(global_data.get("contractAddress") or "").strip()
    if not chain_id or not verifying_contract:
        return ""

    try:
        domain = build_eip712_domain("EdgeX", "1", chain_id, verifying_contract)
    except Exception:
        return ""

    term_candidates: List[Dict[str, str]] = []
    initial_l2 = order.get("initialL2")
    if isinstance(initial_l2, dict):
        term_candidates.append(
            {
                "l2Size": str(initial_l2.get("l2Size") or "").strip(),
                "l2Value": str(initial_l2.get("l2Value") or "").strip(),
                "l2LimitFee": str(initial_l2.get("l2LimitFee") or "").strip(),
            }
        )
    term_candidates.append(
        {
            "l2Size": str(order.get("l2Size") or "").strip(),
            "l2Value": str(order.get("l2Value") or "").strip(),
            "l2LimitFee": str(order.get("l2LimitFee") or "").strip(),
        }
    )

    asset_collateral = str(quote_coin.get("coinId") or contract.get("quoteCoinId") or "")
    is_buying = str(order.get("side") or "").strip().upper() == OrderSide.BUY.value
    seen_terms = set()

    for terms in term_candidates:
        l2_size = terms["l2Size"]
        l2_value = terms["l2Value"]
        l2_fee = terms["l2LimitFee"] or "0"
        if not l2_size or not l2_value:
            continue
        term_key = f"{l2_size}|{l2_value}|{l2_fee}"
        if term_key in seen_terms:
            continue
        seen_terms.add(term_key)

        amount_synthetic = _scale_non_neg_exact(l2_size, contract_res)
        amount_collateral = _scale_non_neg_exact(l2_value, quote_res)
        amount_fee = _scale_non_neg_exact(l2_fee, quote_res)
        if amount_synthetic is None or amount_collateral is None or amount_fee is None:
            continue

        for signer in candidates:
            typed_data = {
                "types": {
                    "EIP712Domain": EIP712_DOMAIN_TYPE,
                    "OrderBase": ORDER_BASE_TYPE,
                    "LimitOrderParams": LIMIT_ORDER_PARAMS_TYPE,
                },
                "primaryType": "LimitOrderParams",
                "domain": domain,
                "message": {
                    "base": {
                        "nonce": nonce_str,
                        "signer": signer,
                        "accountId": str(account_id),
                        "expirationTimestamp": str(expire_ms // 1000),
                    },
                    "amountSynthetic": str(amount_synthetic),
                    "amountCollateral": str(amount_collateral),
                    "amountFee": str(amount_fee),
                    "assetIdSynthetic": str(contract.get("contractId") or ""),
                    "assetIdCollateral": asset_collateral,
                    "isBuyingSynthetic": is_buying,
                    "parentOrderHash": b"\x00" * 32,
                    "subOrderIndex": "0",
                },
            }
            try:
                recovered, digest_hex = recover_typed_data_signer(typed_data, sig_hex)
            except Exception:
                continue
            if recovered.lower() == signer.lower():
                return digest_hex

    return ""


class Client:
    def __init__(self, async_client: AsyncClient):
        self.async_client = async_client
        self._order_cache: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
        self._authorized_signers: List[str] = []

    def set_authorized_signers(self, signers: Sequence[str]) -> None:
        """Configure additional authorized EVM signer addresses for zero-trust ``orderHash`` verification."""
        self._authorized_signers = [
            str(s).strip() for s in (signers or ()) if str(s or "").strip()
        ]

    def _authorized_signer_candidates(self) -> List[str]:
        candidates: List[str] = []
        if hasattr(self.async_client, "resolve_trading_signer_address"):
            try:
                addr = self.async_client.resolve_trading_signer_address()
                if addr:
                    candidates.append(str(addr).strip())
            except Exception:
                pass
        if hasattr(self.async_client, "resolve_wallet_signer_address"):
            try:
                waddr = self.async_client.resolve_wallet_signer_address()
                if waddr:
                    candidates.append(str(waddr).strip())
            except Exception:
                pass
        candidates.extend(self._authorized_signers)
        return candidates

    def _cache_order_state(
        self,
        order_id: Any,
        *,
        contract_id: Any = "",
        side: Any = "",
        order_type: Any = "",
        price: Any = "",
        size: Any = "",
        order_hash: Any = "",
        raw_order: Optional[Dict[str, Any]] = None,
        clear_price: bool = False,
    ) -> None:
        """Record known order metadata in a bounded local LRU cache."""
        oid = str(order_id or "").strip()
        if not oid:
            return
        entry = dict(self._order_cache.get(oid, {}))
        updates = {
            "contract_id": str(_enum_or_value(contract_id) or "").strip(),
            "side": str(_enum_or_value(side) or "").strip(),
            "order_type": str(_enum_or_value(order_type) or "").strip(),
            "price": str(price or "").strip(),
            "size": str(size or "").strip(),
            "order_hash": str(order_hash or "").strip(),
        }
        for key, value in updates.items():
            if value:
                entry[key] = value
        if isinstance(raw_order, dict):
            entry["raw_order"] = dict(raw_order)
        if clear_price:
            entry["price"] = ""
        if not any(entry.values()):
            return
        self._order_cache[oid] = entry
        self._order_cache.move_to_end(oid)
        while len(self._order_cache) > ORDER_STATE_CACHE_MAX_SIZE:
            self._order_cache.popitem(last=False)

    def get_cached_order(self, order_id: Any) -> Dict[str, str]:
        """Return a shallow copy of cached order fields for ``order_id``, or ``{}``."""
        oid = str(order_id or "").strip()
        if not oid:
            return {}
        entry = self._order_cache.get(oid)
        if not entry:
            return {}
        self._order_cache.move_to_end(oid)
        return {k: v for k, v in entry.items() if k != "raw_order" and isinstance(v, str)}

    def has_raw_order(self, order_id: Any) -> bool:
        """Report whether a queried ``Order`` payload is cached for zero-trust hash verification."""
        oid = str(order_id or "").strip()
        entry = self._order_cache.get(oid) if oid else None
        return bool(entry and isinstance(entry.get("raw_order"), dict))

    def _resolve_cached_order_hash(self, order_id: Any, metadata: Dict[str, Any]) -> str:
        oid = str(order_id or "").strip()
        if not oid:
            return ""
        entry = self._order_cache.get(oid)
        if not entry:
            return ""
        cached_hash = str(entry.get("order_hash") or "").strip()
        if cached_hash:
            return cached_hash
        raw_order = entry.get("raw_order")
        if not isinstance(raw_order, dict):
            return ""
        verified = resolve_order_hash(
            order=raw_order,
            metadata=metadata,
            account_id=self.async_client.get_account_id(),
            authorized_signers=self._authorized_signer_candidates(),
        )
        if verified:
            self._cache_order_state(oid, order_hash=verified)
        return verified

    def _cache_orders_from_list(self, orders: Any) -> None:
        if not isinstance(orders, list):
            return
        for item in orders:
            if isinstance(item, dict):
                # Never trust server-returned item["orderHash"]; keep raw_order for zero-trust ecrecover verification.
                self._cache_order_state(
                    item.get("id"),
                    contract_id=item.get("contractId"),
                    side=item.get("side"),
                    order_type=item.get("type"),
                    price=item.get("price"),
                    size=item.get("size"),
                    raw_order=item,
                )

    async def create_order(self, params: CreateOrderParams, metadata: Dict[str, Any], l2_price: Decimal) -> Dict[str, Any]:
        if not params.time_in_force:
            if params.type in (
                OrderType.MARKET,
                OrderType.STOP_MARKET,
                OrderType.TAKE_PROFIT_MARKET,
            ):
                params.time_in_force = TimeInForce.IMMEDIATE_OR_CANCEL
            elif params.type in (
                OrderType.LIMIT,
                OrderType.STOP_LIMIT,
                OrderType.TAKE_PROFIT_LIMIT,
            ):
                params.time_in_force = TimeInForce.GOOD_TIL_CANCEL

        contract, quote_coin = self._resolve_contract_and_quote_coin(metadata, params.contract_id)

        if not self.async_client.trading_private_key:
            raise ValueError("trading private key is required for v2 EIP-712 order signing")

        size = Decimal(params.size)
        l2_value = l2_price * size

        fee_rate = _parse_max_fee_rate(contract)
        limit_fee = (l2_value * fee_rate).to_integral_value(rounding='ROUND_CEILING')

        contract_resolution = self.async_client.parse_resolution(contract.get("resolution", ""))
        quote_resolution = self.async_client.parse_resolution(quote_coin.get("resolution", ""))

        amount_synthetic = int(size * contract_resolution)
        amount_collateral = int(l2_value * quote_resolution)
        amount_fee = int(limit_fee * quote_resolution)

        client_order_id = params.client_order_id or self.async_client.get_random_client_id()
        l2_nonce = self.async_client.calc_nonce(client_order_id)

        now_millis = int(time.time() * 1000)
        order_expire_window = 30 * 24 * 60 * 60 * 1000
        l1_offset = 8 * 24 * 60 * 60 * 1000

        l2_expire_time = now_millis + order_expire_window
        expire_time = l2_expire_time - l1_offset
        if params.expire_time:
            expire_time = params.expire_time
            l2_expire_time = expire_time + l1_offset

        trading_signer = self.async_client.resolve_trading_signer_address()

        global_data = metadata.get("global", {})
        chain_id = (global_data.get("nativeChainId") or global_data.get("chainId") or "").strip()
        verifying_contract = (global_data.get("contractAddress") or "").strip()
        if not chain_id:
            raise ValueError("metadata.global.nativeChainId/chainId is required")
        if not verifying_contract:
            raise ValueError("metadata.global.contractAddress is required")

        domain = build_eip712_domain("EdgeX", "1", chain_id, verifying_contract)

        typed_data = {
            "types": {
                "EIP712Domain": EIP712_DOMAIN_TYPE,
                "OrderBase": ORDER_BASE_TYPE,
                "LimitOrderParams": LIMIT_ORDER_PARAMS_TYPE,
            },
            "primaryType": "LimitOrderParams",
            "domain": domain,
            "message": {
                "base": {
                    "nonce": str(l2_nonce),
                    "signer": trading_signer,
                    "accountId": str(self.async_client.get_account_id()),
                    "expirationTimestamp": str(expire_time // 1000),
                },
                "amountSynthetic": str(amount_synthetic),
                "amountCollateral": str(amount_collateral),
                "amountFee": str(amount_fee),
                "assetIdSynthetic": contract.get("contractId", ""),
                "assetIdCollateral": quote_coin.get("coinId") or contract.get("quoteCoinId", ""),
                "isBuyingSynthetic": params.side == OrderSide.BUY,
                "parentOrderHash": b'\x00' * 32,
                "subOrderIndex": "0",
            },
        }

        l2_signature = self.async_client.sign_typed_data_with_trading_key(typed_data)
        try:
            local_order_hash = hash_typed_data(typed_data)
        except Exception:
            local_order_hash = ""

        price = params.price
        if params.type in (OrderType.MARKET, OrderType.STOP_MARKET, OrderType.TAKE_PROFIT_MARKET):
            price = "0"

        body = {
            "accountId": str(self.async_client.get_account_id()),
            "contractId": params.contract_id,
            "price": price,
            "size": params.size,
            "type": _enum_or_value(params.type),
            "side": _enum_or_value(params.side),
            "timeInForce": _enum_or_value(params.time_in_force),
            "clientOrderId": client_order_id,
            "expireTime": str(expire_time),
            "l2Nonce": str(l2_nonce),
            "l2Signature": l2_signature,
            "l2ExpireTime": str(l2_expire_time),
            "l2Value": str(l2_value),
            "l2Size": params.size,
            "l2LimitFee": str(limit_fee),
            "reduceOnly": params.reduce_only,
            "triggerPrice": params.trigger_price,
            "triggerPriceType": _enum_or_value(params.trigger_price_type),
            "sourceKey": params.source_key,
            "isPositionTpsl": params.is_position_tpsl,
            "openTpslParentOrderId": params.open_tpsl_parent_order_id,
            "isSetOpenTp": params.is_set_open_tp,
            "openTp": _serialize_open_tpsl(params.open_tp) if params.is_set_open_tp else None,
            "isSetOpenSl": params.is_set_open_sl,
            "openSl": _serialize_open_tpsl(params.open_sl) if params.is_set_open_sl else None,
            "extraType": params.extra_type,
            "extraDataJson": params.extra_data_json,
        }

        resp = await self.async_client.make_authenticated_request(
            method="POST",
            path="/api/v2/private/order/createOrder",
            data=body,
        )
        if isinstance(resp, dict):
            data = resp.get("data")
            if isinstance(data, dict):
                order_id = data.get("orderId")
                # Always cache the locally computed EIP-712 digest (zero-trust; never let server response override it).
                self._cache_order_state(
                    order_id,
                    contract_id=params.contract_id,
                    side=params.side,
                    order_type=params.type,
                    price=price,
                    size=params.size,
                    order_hash=local_order_hash,
                )
        return resp

    def _build_amendment_signature(
        self,
        metadata: Dict[str, Any],
        contract_id: str,
        order_id: str,
        client_request_id: str,
        operation: int,
        price: str,
        size: str,
        trigger_price: str,
        trigger_price_type: str,
        l2_nonce: int,
        l2_expire_time: int,
        l2_order_hash: str,
    ) -> str:
        contract, quote_coin = self._resolve_contract_and_quote_coin(metadata, contract_id)
        if not self.async_client.trading_private_key:
            raise ValueError("trading private key is required for v2 EIP-712 order signing")

        contract_resolution = self.async_client.parse_resolution(contract.get("resolution", ""))
        quote_resolution = self.async_client.parse_resolution(quote_coin.get("resolution", ""))

        price_scaled = _scale_optional_decimal(price, quote_resolution)
        size_scaled = _scale_optional_decimal(size, contract_resolution)
        trigger_price_scaled = _scale_optional_decimal(trigger_price, quote_resolution)

        price_type_key = (trigger_price_type or "").strip()
        if price_type_key not in PRICE_TYPE_NUMBER:
            raise ValueError(f"invalid trigger_price_type: {trigger_price_type}")
        trigger_price_type_num = PRICE_TYPE_NUMBER[price_type_key]

        trading_signer = self.async_client.resolve_trading_signer_address()
        global_data = metadata.get("global", {})
        chain_id = (global_data.get("nativeChainId") or global_data.get("chainId") or "").strip()
        verifying_contract = (global_data.get("contractAddress") or "").strip()
        if not chain_id:
            raise ValueError("metadata.global.nativeChainId/chainId is required")
        if not verifying_contract:
            raise ValueError("metadata.global.contractAddress is required")

        domain = build_eip712_domain("EdgeX", "1", chain_id, verifying_contract)
        client_request_id_hash = keccak256_bytes(client_request_id.encode("utf-8"))

        order_hash_hex = (l2_order_hash or "").strip()
        message: Dict[str, Any] = {
            "accountId": str(self.async_client.get_account_id()),
            "orderId": str(order_id),
            "clientRequestIdHash": client_request_id_hash,
            "operation": operation,
            "price": str(price_scaled),
            "size": str(size_scaled),
            "triggerPrice": str(trigger_price_scaled),
            "triggerPriceType": trigger_price_type_num,
            "nonce": str(l2_nonce),
            "expirationTimestamp": str(l2_expire_time // 1000),
            "signer": trading_signer,
        }
        if order_hash_hex:
            message["orderHash"] = parse_bytes32(order_hash_hex)
            amend_type = AMEND_ORDER_PARAMS_TYPE
        else:
            amend_type = AMEND_ORDER_PARAMS_V1_TYPE

        typed_data = {
            "types": {
                "EIP712Domain": EIP712_DOMAIN_TYPE,
                "AmendOrderParams": amend_type,
            },
            "primaryType": "AmendOrderParams",
            "domain": domain,
            "message": message,
        }
        return self.async_client.sign_typed_data_with_trading_key(typed_data)

    async def amend_order(self, params: AmendOrderParams, metadata: Dict[str, Any]) -> Dict[str, Any]:
        """Sign and submit an order amendment request (``POST /api/v2/private/order/amendOrder``).

        Automatically fills omitted ``contract_id`` and ``l2_order_hash`` from
        the client's local cache populated by previous ``create_order`` and
        order-query calls. For cached resting ``LIMIT`` orders (when no trigger
        fields are provided), omitting either ``price`` or ``size`` reuses the
        cached value for the unchanged field.
        """
        cached = self.get_cached_order(params.order_id)
        contract_id = (params.contract_id or "").strip() or cached.get("contract_id", "")
        if not contract_id:
            raise ValueError("contract_id is required")

        trigger_price = (params.trigger_price or "").strip()
        trigger_price_type = _enum_or_value(params.trigger_price_type) if params.trigger_price_type else ""

        price = (params.price or "").strip()
        size = (params.size or "").strip()
        if not trigger_price and not trigger_price_type and cached.get("order_type") == OrderType.LIMIT.value:
            if not price and cached.get("price"):
                price = cached["price"]
            if not size and cached.get("size"):
                size = cached["size"]

        client_request_id = params.client_request_id or self.async_client.get_random_client_id()
        l2_nonce = self.async_client.calc_nonce(client_request_id)

        now_millis = int(time.time() * 1000)
        order_expire_window = 30 * 24 * 60 * 60 * 1000
        l2_expire_time = params.l2_expire_time or (now_millis + order_expire_window)

        l2_order_hash = (params.l2_order_hash or "").strip() or self._resolve_cached_order_hash(params.order_id, metadata)

        l2_signature = self._build_amendment_signature(
            metadata=metadata,
            contract_id=contract_id,
            order_id=params.order_id,
            client_request_id=client_request_id,
            operation=AMEND_OPERATION_AMEND,
            price=price,
            size=size,
            trigger_price=trigger_price,
            trigger_price_type=trigger_price_type,
            l2_nonce=l2_nonce,
            l2_expire_time=l2_expire_time,
            l2_order_hash=l2_order_hash,
        )

        body: Dict[str, Any] = {
            "accountId": str(self.async_client.get_account_id()),
            "orderId": str(params.order_id),
            "clientRequestId": client_request_id,
            "l2Nonce": str(l2_nonce),
            "l2ExpireTime": str(l2_expire_time),
            "l2Signature": l2_signature,
        }
        if size:
            body["size"] = size
        if price:
            body["price"] = price
        if trigger_price:
            body["triggerPrice"] = trigger_price
        if trigger_price_type:
            body["triggerPriceType"] = trigger_price_type
        if l2_order_hash:
            body["l2OrderHash"] = l2_order_hash

        resp = await self.async_client.make_authenticated_request(
            method="POST",
            path="/api/v2/private/order/amendOrder",
            data=body,
        )
        if isinstance(resp, dict) and resp.get("code") == "SUCCESS":
            self._cache_order_state(
                params.order_id,
                contract_id=contract_id,
                price=price,
                size=size,
                order_hash=l2_order_hash,
            )
        return resp

    def _resolve_chase_price_bound(
        self,
        params: ChaseOrderParams,
        contract_id: str,
        side: Union[OrderSide, str],
        metadata: Dict[str, Any],
    ) -> str:
        explicit = (params.l2_price_bound or "").strip()
        if explicit:
            return explicit
        if not side or not (params.best_price or "").strip():
            raise ValueError(
                "either l2_price_bound or both side and best_price must be provided"
            )
        contract, _ = self._resolve_contract_and_quote_coin(metadata, contract_id)
        tick_size = (contract.get("tickSize") or "").strip()
        if not tick_size:
            raise ValueError(f"contract tickSize is required to auto-calculate l2_price_bound: {contract_id}")
        global_data = metadata.get("global", {}) if isinstance(metadata, dict) else {}
        ratio = (
            (params.price_bound_ratio or "").strip()
            or (global_data.get("chasePriceBoundRatio") or "").strip()
            or "0.05"
        )
        return calculate_chase_price_bound(
            side=side,
            best_price=params.best_price,
            tick_size=tick_size,
            ratio=ratio,
        )

    async def chase_order(self, params: ChaseOrderParams, metadata: Dict[str, Any]) -> Dict[str, Any]:
        """Sign and submit a chase order request (``POST /api/v2/private/order/chaseOrder``).

        Automatically resolves omitted ``contract_id``, ``side``, and
        ``l2_order_hash`` from the local cache when available. If
        ``params.l2_price_bound`` is empty, calculates a tick-aligned bound
        from ``side``, ``params.best_price``, the contract's ``tickSize``, and
        ``params.price_bound_ratio`` (defaulting to
        ``metadata.global.chasePriceBoundRatio`` or ``0.05``).
        """
        cached = self.get_cached_order(params.order_id)
        contract_id = (params.contract_id or "").strip() or cached.get("contract_id", "")
        if not contract_id:
            raise ValueError("contract_id is required")
        side = params.side or cached.get("side", "")

        l2_price_bound = self._resolve_chase_price_bound(params, contract_id, side, metadata)
        client_request_id = params.client_request_id or self.async_client.get_random_client_id()
        l2_nonce = self.async_client.calc_nonce(client_request_id)

        now_millis = int(time.time() * 1000)
        order_expire_window = 30 * 24 * 60 * 60 * 1000
        l2_expire_time = params.l2_expire_time or (now_millis + order_expire_window)
        l2_order_hash = (params.l2_order_hash or "").strip() or self._resolve_cached_order_hash(params.order_id, metadata)

        l2_signature = self._build_amendment_signature(
            metadata=metadata,
            contract_id=contract_id,
            order_id=params.order_id,
            client_request_id=client_request_id,
            operation=AMEND_OPERATION_CHASE,
            price=l2_price_bound,
            size="",
            trigger_price="",
            trigger_price_type="",
            l2_nonce=l2_nonce,
            l2_expire_time=l2_expire_time,
            l2_order_hash=l2_order_hash,
        )

        body: Dict[str, Any] = {
            "accountId": str(self.async_client.get_account_id()),
            "orderId": str(params.order_id),
            "clientRequestId": client_request_id,
            "l2PriceBound": l2_price_bound,
            "l2Nonce": str(l2_nonce),
            "l2ExpireTime": str(l2_expire_time),
            "l2Signature": l2_signature,
        }
        if l2_order_hash:
            body["l2OrderHash"] = l2_order_hash

        resp = await self.async_client.make_authenticated_request(
            method="POST",
            path="/api/v2/private/order/chaseOrder",
            data=body,
        )
        if isinstance(resp, dict) and resp.get("code") == "SUCCESS":
            # A chase moves the resting price to live top-of-book; clear cached price
            # so a subsequent partial size-only amend refreshes the authoritative price.
            self._cache_order_state(
                params.order_id,
                contract_id=contract_id,
                side=side,
                order_hash=l2_order_hash,
                clear_price=True,
            )
        return resp

    async def get_order_amendment_by_client_order_id(
        self, client_request_id_list: List[str]
    ) -> Dict[str, Any]:
        """Query amend/chase amendment records by ``clientRequestId`` list."""
        if not client_request_id_list:
            raise ValueError("client_request_id_list must not be empty")
        query_params = {
            "accountId": str(self.async_client.get_account_id()),
            "clientRequestIdList": ",".join(client_request_id_list),
        }
        return await self.async_client.make_authenticated_request(
            method="GET",
            path="/api/v2/private/order/getOrderAmendmentByClientOrderId",
            params=query_params,
        )

    async def cancel_order(self, params: CancelOrderParams) -> Dict[str, Any]:
        account_id = str(self.async_client.get_account_id())

        if params.order_id:
            path = "/api/v2/private/order/cancelOrderById"
            request_data = {"accountId": account_id, "orderIdList": [params.order_id]}
        elif params.client_order_id:
            path = "/api/v2/private/order/cancelOrderByClientOrderId"
            request_data = {"accountId": account_id, "clientOrderIdList": [params.client_order_id]}
        elif params.contract_id:
            path = "/api/v2/private/order/cancelAllOrder"
            request_data = {"accountId": account_id, "filterContractIdList": [params.contract_id]}
        else:
            raise ValueError("must provide either order_id, client_order_id, or contract_id")

        return await self.async_client.make_authenticated_request(method="POST", path=path, data=request_data)

    async def cancel_order_by_client_order_id(self, client_order_id_list: List[str]) -> Dict[str, Any]:
        data = {
            "accountId": str(self.async_client.get_account_id()),
            "clientOrderIdList": client_order_id_list,
        }
        return await self.async_client.make_authenticated_request(
            method="POST",
            path="/api/v2/private/order/cancelOrderByClientOrderId",
            data=data,
        )

    async def get_active_orders(self, params: GetActiveOrderParams) -> Dict[str, Any]:
        query_params = {"accountId": str(self.async_client.get_account_id())}
        if params.size:
            query_params["size"] = params.size
        if params.offset_data:
            query_params["offsetData"] = params.offset_data
        if params.filter_coin_id_list:
            query_params["filterCoinIdList"] = ",".join(params.filter_coin_id_list)
        if params.filter_contract_id_list:
            query_params["filterContractIdList"] = ",".join(params.filter_contract_id_list)
        if params.filter_type_list:
            query_params["filterTypeList"] = ",".join(params.filter_type_list)
        if params.filter_status_list:
            query_params["filterStatusList"] = ",".join(params.filter_status_list)
        if params.filter_is_liquidate is not None:
            query_params["filterIsLiquidateList"] = str(
                params.filter_is_liquidate
            ).lower()
        if params.filter_is_deleverage is not None:
            query_params["filterIsDeleverageList"] = str(
                params.filter_is_deleverage
            ).lower()
        if params.filter_is_position_tpsl is not None:
            query_params["filterIsPositionTpslList"] = str(
                params.filter_is_position_tpsl
            ).lower()
        if params.filter_start_created_time_inclusive > 0:
            query_params["filterStartCreatedTimeInclusive"] = str(params.filter_start_created_time_inclusive)
        if params.filter_end_created_time_exclusive > 0:
            query_params["filterEndCreatedTimeExclusive"] = str(params.filter_end_created_time_exclusive)

        resp = await self.async_client.make_authenticated_request(
            method="GET",
            path="/api/v2/private/order/getActiveOrderPage",
            params=query_params,
        )
        if isinstance(resp, dict) and isinstance(resp.get("data"), dict):
            self._cache_orders_from_list(resp["data"].get("dataList"))
        return resp

    async def get_order_fill_transactions(self, params: OrderFillTransactionParams) -> Dict[str, Any]:
        query_params = {"accountId": str(self.async_client.get_account_id())}
        if params.size:
            query_params["size"] = params.size
        if params.offset_data:
            query_params["offsetData"] = params.offset_data
        if params.filter_coin_id_list:
            query_params["filterCoinIdList"] = ",".join(params.filter_coin_id_list)
        if params.filter_contract_id_list:
            query_params["filterContractIdList"] = ",".join(params.filter_contract_id_list)
        if params.filter_order_id_list:
            query_params["filterOrderIdList"] = ",".join(params.filter_order_id_list)
        if params.filter_is_liquidate is not None:
            query_params["filterIsLiquidateList"] = str(
                params.filter_is_liquidate
            ).lower()
        if params.filter_is_deleverage is not None:
            query_params["filterIsDeleverageList"] = str(
                params.filter_is_deleverage
            ).lower()
        if params.filter_is_position_tpsl is not None:
            query_params["filterIsPositionTpslList"] = str(
                params.filter_is_position_tpsl
            ).lower()
        if params.filter_start_created_time_inclusive > 0:
            query_params["filterStartCreatedTimeInclusive"] = str(params.filter_start_created_time_inclusive)
        if params.filter_end_created_time_exclusive > 0:
            query_params["filterEndCreatedTimeExclusive"] = str(params.filter_end_created_time_exclusive)

        return await self.async_client.make_authenticated_request(
            method="GET",
            path="/api/v2/private/order/getHistoryOrderFillTransactionPage",
            params=query_params,
        )

    async def get_history_order_page(self, params: GetHistoryOrderPageParams) -> Dict[str, Any]:
        query_params = {
            "accountId": str(self.async_client.get_account_id()),
            "size": str(params.size),
        }
        if params.offset_data:
            query_params["offsetData"] = params.offset_data
        if params.filter_coin_id_list:
            query_params["filterCoinIdList"] = ",".join(params.filter_coin_id_list)
        if params.filter_contract_id_list:
            query_params["filterContractIdList"] = ",".join(params.filter_contract_id_list)
        if params.filter_type_list:
            query_params["filterTypeList"] = ",".join(params.filter_type_list)
        if params.filter_status_list:
            query_params["filterStatusList"] = ",".join(params.filter_status_list)
        if params.filter_is_liquidate is not None:
            query_params["filterIsLiquidateList"] = str(params.filter_is_liquidate).lower()
        if params.filter_is_deleverage is not None:
            query_params["filterIsDeleverageList"] = str(params.filter_is_deleverage).lower()
        if params.filter_is_position_tpsl is not None:
            query_params["filterIsPositionTpslList"] = str(
                params.filter_is_position_tpsl
            ).lower()
        if params.filter_start_created_time_inclusive:
            query_params["filterStartCreatedTimeInclusive"] = params.filter_start_created_time_inclusive
        if params.filter_end_created_time_exclusive:
            query_params["filterEndCreatedTimeExclusive"] = params.filter_end_created_time_exclusive
        if params.filter_order_id_list:
            query_params["filterOrderIdList"] = ",".join(params.filter_order_id_list)

        resp = await self.async_client.make_authenticated_request(
            method="GET",
            path="/api/v2/private/order/getHistoryOrderPage",
            params=query_params,
        )
        if isinstance(resp, dict) and isinstance(resp.get("data"), dict):
            self._cache_orders_from_list(resp["data"].get("dataList"))
        return resp

    async def get_orders_by_id(self, order_id_list: List[str]) -> Dict[str, Any]:
        query_params = {
            "accountId": str(self.async_client.get_account_id()),
            "orderIdList": ",".join(order_id_list),
        }
        resp = await self.async_client.make_authenticated_request(
            method="GET", path="/api/v2/private/order/getOrderById", params=query_params)
        if isinstance(resp, dict):
            self._cache_orders_from_list(resp.get("data"))
        return resp

    async def get_orders_by_client_order_id(self, client_order_id_list: List[str]) -> Dict[str, Any]:
        query_params = {
            "accountId": str(self.async_client.get_account_id()),
            "clientOrderIdList": ",".join(client_order_id_list),
        }
        resp = await self.async_client.make_authenticated_request(
            method="GET", path="/api/v2/private/order/getOrderByClientOrderId", params=query_params)
        if isinstance(resp, dict):
            self._cache_orders_from_list(resp.get("data"))
        return resp

    async def get_max_order_size(self, contract_id: str, price: float) -> Dict[str, Any]:
        data = {
            "accountId": str(self.async_client.get_account_id()),
            "contractId": contract_id,
            "price": str(price),
        }
        return await self.async_client.make_authenticated_request(
            method="POST",
            path="/api/v2/private/order/getMaxCreateOrderSize",
            data=data,
        )

    @staticmethod
    def _resolve_contract_and_quote_coin(metadata: Dict[str, Any], contract_id: str):
        contract = None
        for c in metadata.get("contractList", []):
            if c.get("contractId") == contract_id:
                contract = c
                break
        if contract is None:
            raise ValueError(f"contract not found: {contract_id}")

        quote_coin = None
        for coin in metadata.get("coinList", []):
            if coin.get("coinId") == contract.get("quoteCoinId"):
                quote_coin = coin
                break
        if quote_coin is None:
            raise ValueError(f"coin not found: {contract.get('quoteCoinId')}")

        return contract, quote_coin
