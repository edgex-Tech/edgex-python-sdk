from .client import Client
from .order.types import (
    CreateOrderParams,
    CancelOrderParams,
    GetActiveOrderParams,
    OpenTpSlParams,
    OrderFillTransactionParams,
    GetHistoryOrderPageParams,
    OrderType,
    OrderSide,
    TimeInForce,
    TriggerPriceType,
    PositionSide,
    FillType,
)
from .transfer.client import (
    CreateTransferOutParams,
    TransferReason,
    GetTransferOutByIdParams,
    GetTransferInByIdParams,
    GetWithdrawAvailableAmountParams,
)
from .unified_asset.client import (
    CreateSpotDepositParams,
    CreateWithdrawParams,
    ZERO_ADDRESS,
    build_spot_deposit_attempt,
    profile_name_for_asset,
    resolve_withdraw_profile,
)
from .cctp.client import CCTPBridgeClient
from .account.types import PositionMode
from .account.client import (
    GetPositionTransactionPageParams,
    GetCollateralTransactionPageParams,
    GetPositionOrdersParams,
    GetPositionTermPageParams,
    GetAccountAssetSnapshotPageParams,
    GetAccountPageParams,
    SetMarginModeParams,
)
from .quote.client import (
    KlineType,
    PriceType,
    GetKLineParams,
    GetOrderBookDepthParams,
    GetMultiContractKLineParams,
    GetMarketStatusParams,
)


__version__ = "2.1.0"


def __getattr__(name):
    if name == "WebSocketManager":
        from .ws.manager import Manager as WebSocketManager

        return WebSocketManager
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "__version__",
    "Client",
    "CreateOrderParams",
    "CancelOrderParams",
    "GetActiveOrderParams",
    "OpenTpSlParams",
    "OrderFillTransactionParams",
    "GetHistoryOrderPageParams",
    "OrderType",
    "OrderSide",
    "TimeInForce",
    "TriggerPriceType",
    "PositionMode",
    "PositionSide",
    "FillType",
    "CreateTransferOutParams",
    "TransferReason",
    "GetTransferOutByIdParams",
    "GetTransferInByIdParams",
    "GetWithdrawAvailableAmountParams",
    "CreateSpotDepositParams",
    "CreateWithdrawParams",
    "ZERO_ADDRESS",
    "build_spot_deposit_attempt",
    "profile_name_for_asset",
    "resolve_withdraw_profile",
    "CCTPBridgeClient",
    "GetPositionTransactionPageParams",
    "GetCollateralTransactionPageParams",
    "GetPositionOrdersParams",
    "GetPositionTermPageParams",
    "GetAccountAssetSnapshotPageParams",
    "GetAccountPageParams",
    "SetMarginModeParams",
    "KlineType",
    "PriceType",
    "GetKLineParams",
    "GetOrderBookDepthParams",
    "GetMultiContractKLineParams",
    "GetMarketStatusParams",
    "WebSocketManager",
]
