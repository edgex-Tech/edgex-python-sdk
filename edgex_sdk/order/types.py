from enum import Enum
from typing import Any, List, Optional, Type, TypeVar, Union


EnumType = TypeVar("EnumType", bound=Enum)


def _coerce_enum(
    value: Union[EnumType, str],
    enum_type: Type[EnumType],
    field_name: str,
) -> EnumType:
    if isinstance(value, enum_type):
        return value
    try:
        return enum_type(value)
    except (TypeError, ValueError):
        raise ValueError(f"invalid {field_name}: {value}") from None


class OrderType(str, Enum):
    LIMIT = "LIMIT"
    MARKET = "MARKET"
    STOP_LIMIT = "STOP_LIMIT"
    STOP_MARKET = "STOP_MARKET"
    TAKE_PROFIT_LIMIT = "TAKE_PROFIT_LIMIT"
    TAKE_PROFIT_MARKET = "TAKE_PROFIT_MARKET"


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class TimeInForce(str, Enum):
    GOOD_TIL_CANCEL = "GOOD_TIL_CANCEL"
    IMMEDIATE_OR_CANCEL = "IMMEDIATE_OR_CANCEL"
    FILL_OR_KILL = "FILL_OR_KILL"
    POST_ONLY = "POST_ONLY"


class TriggerPriceType(str, Enum):
    LAST_PRICE = "LAST_PRICE"
    ORACLE_PRICE = "ORACLE_PRICE"
    INDEX_PRICE = "INDEX_PRICE"


class OpenTpSlParams:
    def __init__(
        self,
        side: Union[OrderSide, str],
        price: str,
        size: str,
        client_order_id: str,
        trigger_price: str,
        trigger_price_type: Union[TriggerPriceType, str],
        expire_time: str = "",
        l2_nonce: str = "",
        l2_value: str = "",
        l2_size: str = "",
        l2_limit_fee: str = "",
        l2_expire_time: str = "",
        l2_signature: str = "",
    ):
        self.side = _coerce_enum(side, OrderSide, "open TP/SL side")
        self.price = price
        self.size = size
        self.client_order_id = client_order_id
        self.trigger_price = trigger_price
        self.trigger_price_type = _coerce_enum(
            trigger_price_type,
            TriggerPriceType,
            "open TP/SL trigger price type",
        )
        self.expire_time = expire_time
        self.l2_nonce = l2_nonce
        self.l2_value = l2_value
        self.l2_size = l2_size
        self.l2_limit_fee = l2_limit_fee
        self.l2_expire_time = l2_expire_time
        self.l2_signature = l2_signature


class CreateOrderParams:
    def __init__(
        self,
        contract_id: str,
        price: str,
        size: str,
        type: Union[OrderType, str],
        side: Union[OrderSide, str],
        time_in_force: Union[TimeInForce, str] = "",
        client_order_id: str = "",
        expire_time: int = 0,
        reduce_only: bool = False,
        trigger_price: str = "",
        trigger_price_type: Union[TriggerPriceType, str] = "",
        source_key: str = "",
        is_position_tpsl: bool = False,
        open_tpsl_parent_order_id: str = "",
        is_set_open_tp: bool = False,
        open_tp: Optional[Any] = None,
        is_set_open_sl: bool = False,
        open_sl: Optional[Any] = None,
        extra_type: str = "",
        extra_data_json: str = "",
    ):
        self.contract_id = contract_id
        self.price = price
        self.size = size
        self.type = _coerce_enum(type, OrderType, "order type")
        self.side = _coerce_enum(side, OrderSide, "order side")
        self.time_in_force = (
            _coerce_enum(time_in_force, TimeInForce, "time in force")
            if time_in_force
            else ""
        )
        self.client_order_id = client_order_id
        self.expire_time = expire_time
        self.reduce_only = reduce_only
        self.trigger_price = trigger_price

        conditional_types = {
            OrderType.STOP_LIMIT,
            OrderType.STOP_MARKET,
            OrderType.TAKE_PROFIT_LIMIT,
            OrderType.TAKE_PROFIT_MARKET,
        }
        if self.type in conditional_types and not trigger_price:
            raise ValueError(f"trigger_price is required for {self.type.value}")
        if trigger_price_type and not trigger_price:
            raise ValueError("trigger_price_type requires trigger_price")
        if trigger_price:
            self.trigger_price_type = _coerce_enum(
                trigger_price_type or TriggerPriceType.LAST_PRICE,
                TriggerPriceType,
                "trigger price type",
            )
        else:
            self.trigger_price_type = ""

        self.source_key = source_key
        self.is_position_tpsl = is_position_tpsl
        self.open_tpsl_parent_order_id = open_tpsl_parent_order_id
        self.is_set_open_tp = is_set_open_tp
        self.open_tp = open_tp
        self.is_set_open_sl = is_set_open_sl
        self.open_sl = open_sl
        self.extra_type = extra_type
        self.extra_data_json = extra_data_json


class CancelOrderParams:
    def __init__(
        self,
        order_id: str = "",
        client_order_id: str = "",
        contract_id: str = "",
    ):
        self.order_id = order_id
        self.client_order_id = client_order_id
        self.contract_id = contract_id


class AmendOrderParams:
    """Parameters for amending an active order.

    Attributes:
        contract_id: Numeric contract ID of the target order. Optional when
            calling ``Client.amend_order`` — the SDK resolves it automatically
            from its local cache or by looking up ``order_id``.
        order_id: Exchange order ID to amend (required).
        size: Target total order size (must exceed the already filled size).
            For resting limit orders, omit to keep the current order size
            (auto-filled by ``Client.amend_order``).
        price: Target order price aligned to the contract tick size. For
            resting limit orders, omit to keep the current order price
            (auto-filled by ``Client.amend_order``). Omit for market or
            position TP/SL orders.
        trigger_price: Target trigger price for untriggered conditional or TP/SL
            orders. Omit for resting limit orders.
        trigger_price_type: Price source for ``trigger_price`` (``LAST_PRICE``,
            ``ORACLE_PRICE``, or ``INDEX_PRICE``). Required when amending
            untriggered conditional orders; omit for resting limit orders.
        client_request_id: Optional idempotency key for this amendment request.
            Auto-generated when omitted.
        l2_expire_time: Optional signature expiration timestamp in milliseconds.
            Defaults to 30 days from now when omitted or ``0``.
        l2_order_hash: Optional 32-byte hex EIP-712 hash of the target order.
            When omitted, the SDK automatically reuses the cached hash for
            orders created or queried through this client instance.
    """

    def __init__(
        self,
        contract_id: str = "",
        order_id: str = "",
        size: str = "",
        price: str = "",
        trigger_price: str = "",
        trigger_price_type: Union[TriggerPriceType, str] = "",
        client_request_id: str = "",
        l2_expire_time: int = 0,
        l2_order_hash: str = "",
    ):
        if not (order_id or "").strip():
            raise ValueError("order_id is required")
        self.contract_id = contract_id
        self.order_id = order_id
        self.size = size
        self.price = price
        self.trigger_price = trigger_price
        if trigger_price_type:
            self.trigger_price_type = _coerce_enum(
                trigger_price_type,
                TriggerPriceType,
                "trigger price type",
            )
        else:
            self.trigger_price_type = ""
        self.client_request_id = client_request_id
        self.l2_expire_time = l2_expire_time
        self.l2_order_hash = l2_order_hash


class ChaseOrderParams:
    """Parameters for chasing an active limit order to the same-side best quote.

    When calling ``Client.chase_order``, only ``order_id`` is strictly required:
    the SDK can automatically resolve ``contract_id``, ``side``, ``l2_order_hash``,
    and the live top-of-book quote to derive a tick-aligned ``l2_price_bound``.
    For latency-sensitive single-RTT execution, pass ``contract_id`` together
    with either ``l2_price_bound`` or ``side`` + ``best_price``.

    Attributes:
        contract_id: Numeric contract ID of the target order (optional with
            ``Client.chase_order`` when cached or looked up automatically).
        order_id: Exchange order ID to chase (required).
        l2_price_bound: Worst acceptable execution price (upper bound for BUY,
            lower bound for SELL), aligned to the contract tick size. Optional
            when auto-calculated from ``side`` + ``best_price`` or live depth.
        side: Order side (``OrderSide.BUY`` or ``OrderSide.SELL``). Optional
            when ``l2_price_bound`` is provided or cached by the client.
        best_price: Reference top-of-book price (best bid for BUY, best ask for
            SELL) used with ``side`` when ``l2_price_bound`` is empty. When
            omitted on ``Client.chase_order``, the SDK fetches live depth.
        price_bound_ratio: Optional relative protection offset (for example,
            ``"0.05"`` for 5%). Defaults to ``metadata.global.chasePriceBoundRatio``
            (or ``"0.05"`` if unavailable) when auto-computing ``l2_price_bound``.
        client_request_id: Optional idempotency key for this chase request.
            Auto-generated when omitted.
        l2_expire_time: Optional signature expiration timestamp in milliseconds.
            Defaults to 30 days from now when omitted or ``0``.
        l2_order_hash: Optional 32-byte hex EIP-712 hash of the target order.
            When omitted, the SDK automatically reuses the cached hash for
            orders created or queried through this client instance.
    """

    def __init__(
        self,
        contract_id: str = "",
        order_id: str = "",
        l2_price_bound: str = "",
        side: Union[OrderSide, str] = "",
        best_price: str = "",
        price_bound_ratio: str = "",
        client_request_id: str = "",
        l2_expire_time: int = 0,
        l2_order_hash: str = "",
    ):
        if not (order_id or "").strip():
            raise ValueError("order_id is required")
        coerced_side: Union[OrderSide, str] = (
            _coerce_enum(side, OrderSide, "order side") if side else ""
        )
        self.contract_id = contract_id
        self.order_id = order_id
        self.l2_price_bound = l2_price_bound
        self.side = coerced_side
        self.best_price = best_price
        self.price_bound_ratio = price_bound_ratio
        self.client_request_id = client_request_id
        self.l2_expire_time = l2_expire_time
        self.l2_order_hash = l2_order_hash


class GetActiveOrderParams:
    def __init__(
        self,
        size: str = "",
        offset_data: str = "",
        filter_coin_id_list: List[str] = None,
        filter_contract_id_list: List[str] = None,
        filter_type_list: List[str] = None,
        filter_status_list: List[str] = None,
        filter_is_liquidate: Optional[bool] = None,
        filter_is_deleverage: Optional[bool] = None,
        filter_is_position_tpsl: Optional[bool] = None,
        filter_start_created_time_inclusive: int = 0,
        filter_end_created_time_exclusive: int = 0,
    ):
        self.size = size
        self.offset_data = offset_data
        self.filter_coin_id_list = filter_coin_id_list or []
        self.filter_contract_id_list = filter_contract_id_list or []
        self.filter_type_list = filter_type_list or []
        self.filter_status_list = filter_status_list or []
        self.filter_is_liquidate = filter_is_liquidate
        self.filter_is_deleverage = filter_is_deleverage
        self.filter_is_position_tpsl = filter_is_position_tpsl
        self.filter_start_created_time_inclusive = filter_start_created_time_inclusive
        self.filter_end_created_time_exclusive = filter_end_created_time_exclusive


class OrderFillTransactionParams:
    def __init__(
        self,
        size: str = "",
        offset_data: str = "",
        filter_coin_id_list: List[str] = None,
        filter_contract_id_list: List[str] = None,
        filter_order_id_list: List[str] = None,
        filter_is_liquidate: Optional[bool] = None,
        filter_is_deleverage: Optional[bool] = None,
        filter_is_position_tpsl: Optional[bool] = None,
        filter_start_created_time_inclusive: int = 0,
        filter_end_created_time_exclusive: int = 0,
    ):
        self.size = size
        self.offset_data = offset_data
        self.filter_coin_id_list = filter_coin_id_list or []
        self.filter_contract_id_list = filter_contract_id_list or []
        self.filter_order_id_list = filter_order_id_list or []
        self.filter_is_liquidate = filter_is_liquidate
        self.filter_is_deleverage = filter_is_deleverage
        self.filter_is_position_tpsl = filter_is_position_tpsl
        self.filter_start_created_time_inclusive = filter_start_created_time_inclusive
        self.filter_end_created_time_exclusive = filter_end_created_time_exclusive


class GetHistoryOrderPageParams:
    def __init__(
        self,
        size: int = 100,
        offset_data: str = "",
        filter_coin_id_list: List[str] = None,
        filter_contract_id_list: List[str] = None,
        filter_type_list: List[str] = None,
        filter_status_list: List[str] = None,
        filter_is_liquidate: Optional[bool] = None,
        filter_is_deleverage: Optional[bool] = None,
        filter_is_position_tpsl: Optional[bool] = None,
        filter_start_created_time_inclusive: str = "",
        filter_end_created_time_exclusive: str = "",
        filter_order_id_list: List[str] = None,
    ):
        self.size = size
        self.offset_data = offset_data
        self.filter_coin_id_list = filter_coin_id_list or []
        self.filter_contract_id_list = filter_contract_id_list or []
        self.filter_type_list = filter_type_list or []
        self.filter_status_list = filter_status_list or []
        self.filter_is_liquidate = filter_is_liquidate
        self.filter_is_deleverage = filter_is_deleverage
        self.filter_is_position_tpsl = filter_is_position_tpsl
        self.filter_start_created_time_inclusive = filter_start_created_time_inclusive
        self.filter_end_created_time_exclusive = filter_end_created_time_exclusive
        self.filter_order_id_list = filter_order_id_list or []
