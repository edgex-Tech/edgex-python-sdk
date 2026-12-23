import asyncio
import json
import unittest
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from edgex_sdk import (
    CancelOrderParams,
    Client,
    CreateOrderParams,
    FillType,
    GetActiveOrderParams,
    GetCollateralTransactionPageParams,
    GetHistoryOrderPageParams,
    GetPositionTermPageParams,
    GetPositionTransactionPageParams,
    OrderFillTransactionParams,
    OrderSide,
    OrderType,
    PositionMode,
    PositionSide,
)
from edgex_sdk.account import (
    FillType as AccountFillType,
    PositionMode as AccountPositionMode,
    PositionSide as AccountPositionSide,
)
from edgex_sdk.internal.async_client import AsyncClient
from edgex_sdk.internal.auth import build_hmac_signature, get_value
from edgex_sdk.order import (
    FillType as OrderFillType,
    PositionSide as OrderPositionSide,
)
from edgex_sdk.ws.client import Client as WsClient


class _MockResponse:
    def __init__(self, payload):
        self.status = 200
        self._payload = payload

    async def json(self):
        return self._payload

    async def text(self):
        return json.dumps(self._payload)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return False


class _RecordingSession:
    def __init__(self, response_payload=None):
        self.closed = False
        self.calls = []
        self.response_payload = response_payload or {"code": "SUCCESS", "data": {}}

    def request(self, method, url, json=None, params=None, headers=None):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "json": json,
                "params": params,
                "headers": headers or {},
            }
        )
        return _MockResponse(self.response_payload)

    async def close(self):
        self.closed = True


class HedgeModeEnumTest(unittest.TestCase):
    def test_enum_exports_and_str_serialization(self):
        self.assertIs(PositionMode, AccountPositionMode)
        self.assertIs(PositionSide, AccountPositionSide)
        self.assertIs(PositionSide, OrderPositionSide)
        self.assertIs(FillType, AccountFillType)
        self.assertIs(FillType, OrderFillType)

        # Verify Python 3.11+ str() safety (must NOT return "PositionMode.HEDGE" etc.)
        self.assertEqual(str(PositionMode.ONE_WAY), "ONE_WAY")
        self.assertEqual(str(PositionMode.HEDGE), "HEDGE")
        self.assertEqual(str(PositionSide.BOTH), "BOTH")
        self.assertEqual(str(PositionSide.LONG), "LONG")
        self.assertEqual(str(PositionSide.SHORT), "SHORT")
        self.assertEqual(str(FillType.NORMAL), "NORMAL")
        self.assertEqual(str(FillType.LIQUIDATE_HEDGE), "LIQUIDATE_HEDGE")

        # Verify auth.get_value handles Enum directly without leaking class prefix
        self.assertEqual(get_value(PositionMode.HEDGE), "HEDGE")
        self.assertEqual(
            get_value({"filterPositionSideList": [PositionSide.LONG, PositionSide.SHORT]}),
            "filterPositionSideList=LONG&SHORT",
        )


class HedgeModeEndToEndHTTPTest(unittest.TestCase):
    def setUp(self):
        self.api_key = "hedge-api-key"
        self.api_passphrase = "hedge-passphrase"
        self.api_secret = "hedge-secret"
        self.trading_private_key = (
            "59c6995e998f97a5a0044966f0945380f7d7f4fbcbe8f85f8f19853f51e7f7b4"
        )
        self.client = Client(
            base_url="https://testnet.edgex.exchange",
            account_id=12345,
            api_key=self.api_key,
            api_passphrase=self.api_passphrase,
            api_secret=self.api_secret,
            trading_private_key=self.trading_private_key,
        )
        self.session = _RecordingSession()
        self.client.async_client._session = self.session
        self.metadata = {
            "data": {
                "global": {
                    "nativeChainId": "42161",
                    "contractAddress": "0x0000000000000000000000000000000000000001",
                },
                "coinList": [{"coinId": "2", "resolution": "1000000"}],
                "contractList": [
                    {
                        "contractId": "10000001",
                        "quoteCoinId": "2",
                        "tickSize": "0.1",
                        "resolution": "1000000000",
                        "defaultTakerFeeRate": "0.0005",
                        "defaultMakerFeeRate": "0.0002",
                    }
                ],
            }
        }
        self.client.get_metadata = AsyncMock(return_value=self.metadata)

    def _assert_hmac(self, call, method, path, expected_body):
        headers = call["headers"]
        timestamp = headers["X-edgeX-Timestamp"]
        expected_sig = build_hmac_signature(
            self.api_secret, timestamp, method, path, expected_body
        )
        self.assertEqual(headers["X-edgeX-Api-Key"], self.api_key)
        self.assertEqual(headers["X-edgeX-Passphrase"], self.api_passphrase)
        self.assertEqual(headers["X-edgeX-Signature"], expected_sig)

    def test_get_and_set_position_mode(self):
        # GET /api/v2/private/account/getPositionMode
        self.session.response_payload = {
            "code": "SUCCESS",
            "data": {"positionMode": "HEDGE"},
        }
        with patch("time.time", return_value=1718000000.123):
            res = asyncio.run(self.client.get_position_mode())
        self.assertEqual(res["data"]["positionMode"], "HEDGE")
        call = self.session.calls[-1]
        self.assertEqual(call["method"], "GET")
        self.assertEqual(
            call["url"],
            "https://testnet.edgex.exchange/api/v2/private/account/getPositionMode",
        )
        self.assertEqual(call["params"], {"accountId": "12345"})
        self._assert_hmac(
            call, "GET", "/api/v2/private/account/getPositionMode", "accountId=12345"
        )

        # POST /api/v2/private/account/setPositionMode with Enum
        self.session.response_payload = {
            "code": "SUCCESS",
            "data": {"id": "12345", "positionMode": "HEDGE"},
        }
        with patch("time.time", return_value=1718000001.456):
            res = asyncio.run(self.client.set_position_mode(PositionMode.HEDGE))
        self.assertEqual(res["data"]["positionMode"], "HEDGE")
        call = self.session.calls[-1]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(
            call["url"],
            "https://testnet.edgex.exchange/api/v2/private/account/setPositionMode",
        )
        self.assertEqual(
            call["json"], {"accountId": "12345", "positionMode": "HEDGE"}
        )
        self.assertIs(type(call["json"]["positionMode"]), str)
        self.assertNotIn("l2Signature", call["json"])
        self._assert_hmac(
            call,
            "POST",
            "/api/v2/private/account/setPositionMode",
            "accountId=12345&positionMode=HEDGE",
        )

        # POST /api/v2/private/account/setPositionMode with string
        with patch("time.time", return_value=1718000002.789):
            asyncio.run(self.client.set_position_mode("ONE_WAY"))
        call = self.session.calls[-1]
        self.assertEqual(
            call["json"], {"accountId": "12345", "positionMode": "ONE_WAY"}
        )
        self.assertIs(type(call["json"]["positionMode"]), str)
        self._assert_hmac(
            call,
            "POST",
            "/api/v2/private/account/setPositionMode",
            "accountId=12345&positionMode=ONE_WAY",
        )

        # Invalid position mode raises ValueError
        for invalid in ("hedge", "BOTH", "", "POSITION_MODE_HEDGE"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                asyncio.run(self.client.set_position_mode(invalid))

    def test_create_order_position_side_and_l2_signature_preserved(self):
        expire_ms = 1780000000000
        # 1. Omitted (None)
        asyncio.run(
            self.client.create_order(
                CreateOrderParams(
                    contract_id="10000001",
                    price="2000",
                    size="0.1",
                    type=OrderType.LIMIT,
                    side=OrderSide.BUY,
                    client_order_id="fixed-cid-1",
                    expire_time=expire_ms,
                )
            )
        )
        body_none = self.session.calls[-1]["json"]
        self.assertNotIn("positionSide", body_none)

        # 2. Set via PositionSide.LONG enum
        asyncio.run(
            self.client.create_order(
                CreateOrderParams(
                    contract_id="10000001",
                    price="2000",
                    size="0.1",
                    type=OrderType.LIMIT,
                    side=OrderSide.BUY,
                    client_order_id="fixed-cid-1",
                    expire_time=expire_ms,
                    position_side=PositionSide.LONG,
                )
            )
        )
        call_long = self.session.calls[-1]
        body_long = call_long["json"]
        self.assertEqual(body_long["positionSide"], "LONG")
        self.assertIs(type(body_long["positionSide"]), str)
        # L2 signature must be identical (positionSide is NOT part of L2 signature)
        self.assertEqual(body_long["l2Signature"], body_none["l2Signature"])
        self._assert_hmac(
            call_long,
            "POST",
            "/api/v2/private/order/createOrder",
            get_value(body_long),
        )

        # 3. create_limit_order & create_market_order convenience wrappers
        asyncio.run(
            self.client.create_limit_order(
                contract_id="10000001",
                size="0.1",
                price="2000",
                side=OrderSide.SELL,
                position_side=PositionSide.LONG,
            )
        )
        self.assertEqual(self.session.calls[-1]["json"]["positionSide"], "LONG")
        self.assertIs(type(self.session.calls[-1]["json"]["positionSide"]), str)

        self.client.get_24_hour_quote = AsyncMock(
            return_value={"data": [{"oraclePrice": "2000"}]}
        )
        asyncio.run(
            self.client.create_market_order(
                contract_id="10000001",
                size="0.1",
                side=OrderSide.BUY,
                position_side="SHORT",
            )
        )
        self.assertEqual(self.session.calls[-1]["json"]["positionSide"], "SHORT")
        self.assertIs(type(self.session.calls[-1]["json"]["positionSide"]), str)

        # 4. Invalid position_side rejected
        with self.assertRaises(ValueError):
            CreateOrderParams(
                contract_id="10000001",
                price="2000",
                size="0.1",
                type=OrderType.LIMIT,
                side=OrderSide.BUY,
                position_side="long",
            )

    def test_get_max_order_size_position_side(self):
        # Omitted
        asyncio.run(self.client.get_max_order_size("10000001", Decimal("2500")))
        call_none = self.session.calls[-1]
        self.assertEqual(
            call_none["url"],
            "https://testnet.edgex.exchange/api/v2/private/order/getMaxCreateOrderSize",
        )
        self.assertNotIn("positionSide", call_none["json"])
        self._assert_hmac(
            call_none,
            "POST",
            "/api/v2/private/order/getMaxCreateOrderSize",
            "accountId=12345&contractId=10000001&price=2500.0",
        )

        # With PositionSide.LONG
        asyncio.run(
            self.client.get_max_order_size(
                "10000001", Decimal("2500"), position_side=PositionSide.LONG
            )
        )
        call_long = self.session.calls[-1]
        self.assertEqual(call_long["json"]["positionSide"], "LONG")
        self.assertIs(type(call_long["json"]["positionSide"]), str)
        self._assert_hmac(
            call_long,
            "POST",
            "/api/v2/private/order/getMaxCreateOrderSize",
            "accountId=12345&contractId=10000001&positionSide=LONG&price=2500.0",
        )

    def test_cancel_order_with_and_without_contract_id(self):
        # 1. With contract_id + filter_position_side_list
        asyncio.run(
            self.client.cancel_order(
                CancelOrderParams(
                    contract_id="10000001",
                    filter_position_side_list=[PositionSide.LONG, PositionSide.SHORT],
                )
            )
        )
        call = self.session.calls[-1]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(
            call["url"],
            "https://testnet.edgex.exchange/api/v2/private/order/cancelAllOrder",
        )
        self.assertEqual(
            call["json"],
            {
                "accountId": "12345",
                "filterContractIdList": ["10000001"],
                "filterPositionSideList": ["LONG", "SHORT"],
            },
        )
        for item in call["json"]["filterPositionSideList"]:
            self.assertIs(type(item), str)
        self._assert_hmac(
            call,
            "POST",
            "/api/v2/private/order/cancelAllOrder",
            "accountId=12345&filterContractIdList=10000001&filterPositionSideList=LONG&SHORT",
        )

        # 2. WITHOUT contract_id (must still enter cancelAllOrder!)
        asyncio.run(
            self.client.cancel_order(
                CancelOrderParams(
                    filter_position_side_list=[PositionSide.LONG, "SHORT"],
                )
            )
        )
        call_no_contract = self.session.calls[-1]
        self.assertEqual(
            call_no_contract["url"],
            "https://testnet.edgex.exchange/api/v2/private/order/cancelAllOrder",
        )
        self.assertNotIn("filterContractIdList", call_no_contract["json"])
        self.assertEqual(
            call_no_contract["json"],
            {
                "accountId": "12345",
                "filterPositionSideList": ["LONG", "SHORT"],
            },
        )
        for item in call_no_contract["json"]["filterPositionSideList"]:
            self.assertIs(type(item), str)
        self._assert_hmac(
            call_no_contract,
            "POST",
            "/api/v2/private/order/cancelAllOrder",
            "accountId=12345&filterPositionSideList=LONG&SHORT",
        )

        # 3. With contract_id only (omits filterPositionSideList)
        asyncio.run(
            self.client.cancel_order(CancelOrderParams(contract_id="10000001"))
        )
        call_contract_only = self.session.calls[-1]
        self.assertNotIn("filterPositionSideList", call_contract_only["json"])

        # 4. Empty params raises ValueError
        with self.assertRaises(ValueError):
            asyncio.run(self.client.cancel_order(CancelOrderParams()))

    def test_all_seven_get_endpoints_filter_position_side_list(self):
        sides = [PositionSide.LONG, PositionSide.SHORT]
        cases = [
            (
                "get_position_transaction_page",
                "/api/v2/private/account/getPositionTransactionPage",
                lambda s: self.client.account.get_position_transaction_page(
                    GetPositionTransactionPageParams(
                        size="10", filter_position_side_list=s
                    )
                ),
            ),
            (
                "get_position_term_page",
                "/api/v2/private/account/getPositionTermPage",
                lambda s: self.client.account.get_position_term_page(
                    GetPositionTermPageParams(size="10", filter_position_side_list=s)
                ),
            ),
            (
                "get_collateral_transaction_page",
                "/api/v2/private/account/getCollateralTransactionPage",
                lambda s: self.client.account.get_collateral_transaction_page(
                    GetCollateralTransactionPageParams(
                        size="10", filter_position_side_list=s
                    )
                ),
            ),
            (
                "get_position_by_contract_id",
                "/api/v2/private/account/getPositionByContractId",
                lambda s: self.client.account.get_position_by_contract_id(
                    ["10000001"], filter_position_side_list=s
                ),
            ),
            (
                "get_active_orders",
                "/api/v2/private/order/getActiveOrderPage",
                lambda s: self.client.order.get_active_orders(
                    GetActiveOrderParams(size="10", filter_position_side_list=s)
                ),
            ),
            (
                "get_history_order_page",
                "/api/v2/private/order/getHistoryOrderPage",
                lambda s: self.client.order.get_history_order_page(
                    GetHistoryOrderPageParams(size=10, filter_position_side_list=s)
                ),
            ),
            (
                "get_order_fill_transactions",
                "/api/v2/private/order/getHistoryOrderFillTransactionPage",
                lambda s: self.client.order.get_order_fill_transactions(
                    OrderFillTransactionParams(size="10", filter_position_side_list=s)
                ),
            ),
        ]

        for name, expected_path, invoke in cases:
            with self.subTest(endpoint=name, case="with_sides"):
                asyncio.run(invoke(sides))
                call = self.session.calls[-1]
                self.assertEqual(call["method"], "GET")
                self.assertEqual(
                    call["url"], f"https://testnet.edgex.exchange{expected_path}"
                )
                self.assertEqual(
                    call["params"]["filterPositionSideList"], "LONG,SHORT"
                )
                self.assertIs(type(call["params"]["filterPositionSideList"]), str)
                expected_qs = "&".join(
                    f"{k}={v}" for k, v in sorted(call["params"].items())
                )
                self._assert_hmac(call, "GET", expected_path, expected_qs)

            with self.subTest(endpoint=name, case="omitted_when_none"):
                asyncio.run(invoke(None))
                call = self.session.calls[-1]
                self.assertNotIn("filterPositionSideList", call["params"])

            with self.subTest(endpoint=name, case="omitted_when_empty"):
                asyncio.run(invoke([]))
                call = self.session.calls[-1]
                self.assertNotIn("filterPositionSideList", call["params"])


class HedgeModeWebSocketDispatchTest(unittest.TestCase):
    def test_private_trade_event_dispatches_position_term_list(self):
        ws_client = WsClient("wss://example", True, 123)
        received = []
        ws_client.on_message("positionTermList", received.append)

        # Non-empty positionTermList must dispatch
        msg_obj = {
            "type": "trade-event",
            "content": {
                "event": "ORDER_UPDATE",
                "data": {
                    "positionTermList": [
                        {
                            "termCount": 4,
                            "positionSide": "SHORT",
                            "lastCloseFillType": "LIQUIDATE_HEDGE",
                        }
                    ]
                },
            },
        }
        raw = json.dumps(msg_obj)
        ws_client._dispatch_private_trade_event(raw, msg_obj)
        self.assertEqual(received, [raw])

        # Empty positionTermList must NOT dispatch
        empty_obj = {
            "type": "trade-event",
            "content": {"event": "ORDER_UPDATE", "data": {"positionTermList": []}},
        }
        ws_client._dispatch_private_trade_event(json.dumps(empty_obj), empty_obj)
        self.assertEqual(len(received), 1)

    def test_private_trade_event_dispatches_event_name_and_all_gateway_groups(self):
        import edgex_sdk

        self.assertEqual(edgex_sdk.__version__, "2.1.0")

        ws_client = WsClient("wss://example", True, 123)
        calls = {}
        for key in (
            "POSITION_MODE_UPDATE",
            "account",
            "strategy",
            "forceTradeList",
            "forceWithdrawList",
            "oraclePriceList",
            "bonusBalanceChangeEvent",
            "collateral",
        ):
            calls[key] = 0
            ws_client.on_message(key, lambda _m, k=key: calls.__setitem__(k, calls[k] + 1))

        msg_obj = {
            "type": "trade-event",
            "content": {
                "event": "POSITION_MODE_UPDATE",
                "accountId": "830130555247919588",
                "data": {
                    "account": [{"id": "830130555247919588", "positionMode": "HEDGE"}],
                    "collateral": [],
                    "strategy": [{"strategyId": "1", "strategyType": "TWAP"}],
                    "forceTradeList": [{"id": "2"}],
                    "forceWithdrawList": [{"id": "3"}],
                    "oraclePriceList": [{"contractId": "10000001", "price": "95000"}],
                    "bonusBalanceChangeEvent": [{"bonusEventId": "b1"}],
                },
            },
        }
        ws_client._dispatch_private_trade_event(json.dumps(msg_obj), msg_obj)
        self.assertEqual(calls["POSITION_MODE_UPDATE"], 1)
        self.assertEqual(calls["account"], 1)
        self.assertEqual(calls["strategy"], 1)
        self.assertEqual(calls["forceTradeList"], 1)
        self.assertEqual(calls["forceWithdrawList"], 1)
        self.assertEqual(calls["oraclePriceList"], 1)
        self.assertEqual(calls["bonusBalanceChangeEvent"], 1)
        self.assertEqual(calls["collateral"], 0)


if __name__ == "__main__":
    unittest.main()
