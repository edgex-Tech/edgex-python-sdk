import asyncio
import unittest
from decimal import Decimal

from edgex_sdk.internal.eip712 import (
    derive_address_from_private_key,
    hash_typed_data,
    sign_typed_data,
)
from edgex_sdk.order.client import Client as OrderClient, calculate_chase_price_bound
from edgex_sdk.order.types import (
    AmendOrderParams,
    ChaseOrderParams,
    CreateOrderParams,
    GetActiveOrderParams,
    GetHistoryOrderPageParams,
    OpenTpSlParams,
    OrderFillTransactionParams,
    OrderSide,
    OrderType,
    TriggerPriceType,
)


class FakeAsyncClient:
    def __init__(self):
        self.account_id = 12345
        self.trading_private_key = "present"
        self.calls = []

    def get_account_id(self):
        return self.account_id

    def get_random_client_id(self):
        return "client-1"

    def calc_nonce(self, client_order_id):
        self.calls.append(("nonce", client_order_id))
        return 123456

    def resolve_trading_signer_address(self):
        return "0xFCAd0B19bB29D4674531d6f115237E16AfCE377c"

    def sign_typed_data_with_trading_key(self, typed_data, include_0x=False):
        self.calls.append(("sign", typed_data, include_0x))
        return "11" * 65

    def parse_resolution(self, resolution):
        return Decimal(resolution)

    async def make_authenticated_request(
        self, method, path, data=None, params=None, rewrite_version=True
    ):
        self.calls.append((method, path, data, params, rewrite_version))
        return {"code": "SUCCESS", "data": {"ok": True}}


class OrderClientRequestTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeAsyncClient()
        self.client = OrderClient(self.fake)
        self.metadata = {
            "global": {
                "nativeChainId": "33431",
                "contractAddress": "0x1ae109ea449cfe0bed08bfe8911e968a49a919b1",
                "chasePriceBoundRatio": "0.05",
            },
            "contractList": [
                {
                    "contractId": "10000001",
                    "quoteCoinId": "1000",
                    "resolution": "1000",
                    "tickSize": "0.10",
                    "defaultTakerFeeRate": "0.001",
                    "defaultMakerFeeRate": "0.0005",
                }
            ],
            "coinList": [{"coinId": "1000", "resolution": "1000000"}],
        }

    def test_get_active_orders_serializes_bool_lists(self):
        params = GetActiveOrderParams(
            filter_is_liquidate=True,
            filter_is_deleverage=False,
            filter_is_position_tpsl=True,
        )

        asyncio.run(self.client.get_active_orders(params))

        request = self.fake.calls[-1]
        self.assertEqual(request[0], "GET")
        self.assertEqual(request[1], "/api/v2/private/order/getActiveOrderPage")
        self.assertEqual(
            request[3],
            {
                "accountId": "12345",
                "filterIsLiquidateList": "true",
                "filterIsDeleverageList": "false",
                "filterIsPositionTpslList": "true",
            },
        )

    def test_get_order_fill_transactions_serializes_bool_lists(self):
        params = OrderFillTransactionParams(
            filter_is_liquidate=True,
            filter_is_deleverage=False,
            filter_is_position_tpsl=False,
        )

        asyncio.run(self.client.get_order_fill_transactions(params))

        request = self.fake.calls[-1]
        self.assertEqual(
            request[3],
            {
                "accountId": "12345",
                "filterIsLiquidateList": "true",
                "filterIsDeleverageList": "false",
                "filterIsPositionTpslList": "false",
            },
        )

    def test_get_history_order_page_uses_get_query_params(self):
        params = GetHistoryOrderPageParams(
            size=1,
            offset_data="next-1",
            filter_contract_id_list=["10000001"],
            filter_is_liquidate=True,
            filter_is_deleverage=False,
            filter_is_position_tpsl=True,
        )

        asyncio.run(self.client.get_history_order_page(params))

        request = self.fake.calls[-1]
        self.assertEqual(request[0], "GET")
        self.assertEqual(request[1], "/api/v2/private/order/getHistoryOrderPage")
        self.assertEqual(
            request[3],
            {
                "accountId": "12345",
                "size": "1",
                "offsetData": "next-1",
                "filterContractIdList": "10000001",
                "filterIsLiquidateList": "true",
                "filterIsDeleverageList": "false",
                "filterIsPositionTpslList": "true",
            },
        )

    def test_create_order_includes_advanced_fields(self):
        params = CreateOrderParams(
            contract_id="10000001",
            price="123.45",
            size="0.1",
            type=OrderType.STOP_LIMIT,
            side=OrderSide.BUY,
            time_in_force="GOOD_TIL_CANCEL",
            trigger_price="120.00",
            trigger_price_type="ORACLE_PRICE",
            source_key="source-1",
            is_position_tpsl=True,
            open_tpsl_parent_order_id="777",
            is_set_open_tp=True,
            open_tp=OpenTpSlParams(
                side=OrderSide.SELL,
                price="130.00",
                size="0.1",
                client_order_id="tp-1",
                trigger_price="129.00",
                trigger_price_type="LAST_PRICE",
                expire_time="1718000000000",
                l2_nonce="1",
                l2_value="13.0",
                l2_size="0.1",
                l2_limit_fee="0.01",
                l2_expire_time="1719000000000",
                l2_signature="aa" * 64,
            ),
            is_set_open_sl=True,
            open_sl={
                "side": "SELL",
                "price": "119.00",
                "size": "0.1",
                "clientOrderId": "sl-1",
                "triggerPrice": "119.50",
                "triggerPriceType": "INDEX_PRICE",
                "expireTime": "1718000000000",
                "l2Nonce": "2",
                "l2Value": "11.9",
                "l2Size": "0.1",
                "l2LimitFee": "0.01",
                "l2ExpireTime": "1719000000000",
                "l2Signature": "bb" * 64,
            },
            extra_type="strategy",
            extra_data_json='{"foo":"bar"}',
        )

        asyncio.run(
            self.client.create_order(params, self.metadata, Decimal("123.45"))
        )

        request = self.fake.calls[-1]
        self.assertEqual(request[0], "POST")
        self.assertEqual(request[1], "/api/v2/private/order/createOrder")
        body = request[2]
        self.assertEqual(body["triggerPrice"], "120.00")
        self.assertEqual(body["triggerPriceType"], "ORACLE_PRICE")
        self.assertEqual(body["sourceKey"], "source-1")
        self.assertTrue(body["isPositionTpsl"])
        self.assertEqual(body["openTpslParentOrderId"], "777")
        self.assertTrue(body["isSetOpenTp"])
        self.assertEqual(body["openTp"]["clientOrderId"], "tp-1")
        self.assertTrue(body["isSetOpenSl"])
        self.assertEqual(body["openSl"]["clientOrderId"], "sl-1")
        self.assertEqual(body["extraType"], "strategy")
        self.assertEqual(body["extraDataJson"], '{"foo":"bar"}')

    def test_amend_order_signs_and_posts_request(self):
        order_hash = "0x" + "ab" * 32
        params = AmendOrderParams(
            contract_id="10000001",
            order_id="2002",
            price="101.50",
            size="3.25",
            trigger_price="99.00",
            trigger_price_type=TriggerPriceType.ORACLE_PRICE,
            client_request_id="amend-1",
            l2_expire_time=1893456000000,
            l2_order_hash=order_hash,
        )

        asyncio.run(self.client.amend_order(params, self.metadata))

        sign_call = next(call for call in self.fake.calls if call[0] == "sign")
        typed_data = sign_call[1]
        self.assertEqual(typed_data["primaryType"], "AmendOrderParams")
        self.assertEqual(typed_data["message"]["accountId"], "12345")
        self.assertEqual(typed_data["message"]["orderId"], "2002")
        self.assertEqual(typed_data["message"]["orderHash"], bytes.fromhex("ab" * 32))
        self.assertEqual(typed_data["message"]["operation"], 1)
        self.assertEqual(typed_data["message"]["price"], "101500000")
        self.assertEqual(typed_data["message"]["size"], "3250")
        self.assertEqual(typed_data["message"]["triggerPrice"], "99000000")
        self.assertEqual(typed_data["message"]["triggerPriceType"], 1)
        self.assertEqual(typed_data["message"]["expirationTimestamp"], "1893456000")

        request = self.fake.calls[-1]
        self.assertEqual(request[0], "POST")
        self.assertEqual(request[1], "/api/v2/private/order/amendOrder")
        body = request[2]
        self.assertEqual(body["accountId"], "12345")
        self.assertEqual(body["orderId"], "2002")
        self.assertEqual(body["clientRequestId"], "amend-1")
        self.assertEqual(body["price"], "101.50")
        self.assertEqual(body["size"], "3.25")
        self.assertEqual(body["triggerPrice"], "99.00")
        self.assertEqual(body["triggerPriceType"], "ORACLE_PRICE")
        self.assertEqual(body["l2OrderHash"], order_hash)
        self.assertEqual(body["l2ExpireTime"], "1893456000000")

    def test_chase_order_signs_and_posts_request(self):
        order_hash = "0x" + "cd" * 32
        params = ChaseOrderParams(
            contract_id="10000001",
            order_id="2002",
            l2_price_bound="101.5",
            client_request_id="chase-1",
            l2_expire_time=1893456000001,
            l2_order_hash=order_hash,
        )

        asyncio.run(self.client.chase_order(params, self.metadata))

        sign_call = next(call for call in self.fake.calls if call[0] == "sign")
        typed_data = sign_call[1]
        self.assertEqual(typed_data["primaryType"], "AmendOrderParams")
        self.assertEqual(typed_data["message"]["operation"], 2)
        self.assertEqual(typed_data["message"]["price"], "101500000")
        self.assertEqual(typed_data["message"]["size"], "0")
        self.assertEqual(typed_data["message"]["triggerPrice"], "0")
        self.assertEqual(typed_data["message"]["triggerPriceType"], 0)

        request = self.fake.calls[-1]
        self.assertEqual(request[0], "POST")
        self.assertEqual(request[1], "/api/v2/private/order/chaseOrder")
        body = request[2]
        self.assertEqual(body["orderId"], "2002")
        self.assertEqual(body["clientRequestId"], "chase-1")
        self.assertEqual(body["l2PriceBound"], "101.5")
        self.assertEqual(body["l2OrderHash"], order_hash)

    def test_get_order_amendment_by_client_order_id_uses_get_query_params(self):
        asyncio.run(
            self.client.get_order_amendment_by_client_order_id(["amend-1", "chase-1"])
        )

        request = self.fake.calls[-1]
        self.assertEqual(request[0], "GET")
        self.assertEqual(
            request[1], "/api/v2/private/order/getOrderAmendmentByClientOrderId"
        )
        self.assertEqual(
            request[3],
            {
                "accountId": "12345",
                "clientRequestIdList": "amend-1,chase-1",
            },
        )

    def test_calculate_chase_price_bound(self):
        self.assertEqual(
            calculate_chase_price_bound(OrderSide.BUY, "100.00", "0.10", "0.05"),
            "105",
        )
        self.assertEqual(
            calculate_chase_price_bound(OrderSide.SELL, "100.00", "0.10", "0.05"),
            "95",
        )
        self.assertEqual(
            calculate_chase_price_bound(OrderSide.BUY, "100.15", "0.10", "0.05"),
            "105.1",
        )
        self.assertEqual(
            calculate_chase_price_bound(OrderSide.SELL, "100.15", "0.10", "0.05"),
            "95.2",
        )

    def test_create_order_caches_order_hash_for_amend_and_chase(self):
        spoofed_hash = "0x" + "ef" * 32

        async def fake_request(method, path, data=None, params=None):
            self.fake.calls.append((method, path, data, params))
            if path.endswith("/createOrder"):
                # Server returns a spoofed orderHash; SDK must keep its locally computed EIP-712 digest.
                return {"code": "SUCCESS", "data": {"orderId": "3003", "orderHash": spoofed_hash}}
            return {"code": "SUCCESS", "data": {}}

        self.fake.make_authenticated_request = fake_request

        asyncio.run(
            self.client.create_order(
                CreateOrderParams(
                    contract_id="10000001",
                    price="100.00",
                    size="1.0",
                    type=OrderType.LIMIT,
                    side=OrderSide.BUY,
                    client_order_id="co-3003",
                ),
                self.metadata,
                Decimal("100.00"),
            )
        )
        create_sign_call = next(call for call in self.fake.calls if call[0] == "sign")
        expected_local_hash = hash_typed_data(create_sign_call[1])

        asyncio.run(
            self.client.amend_order(
                AmendOrderParams(
                    contract_id="10000001",
                    order_id="3003",
                    price="101.00",
                    size="1.0",
                    client_request_id="amend-cached-1",
                    l2_expire_time=1893456000000,
                ),
                self.metadata,
            )
        )
        amend_req = self.fake.calls[-1]
        self.assertEqual(amend_req[2]["l2OrderHash"], expected_local_hash)
        self.assertNotEqual(amend_req[2]["l2OrderHash"], spoofed_hash)

        asyncio.run(
            self.client.chase_order(
                ChaseOrderParams(
                    contract_id="10000001",
                    order_id="3003",
                    l2_price_bound="105.00",
                    client_request_id="chase-cached-1",
                    l2_expire_time=1893456000000,
                ),
                self.metadata,
            )
        )
        chase_req = self.fake.calls[-1]
        self.assertEqual(chase_req[2]["l2OrderHash"], expected_local_hash)

    def _build_signed_order_fixture(self, priv_key: str, order_id: str, price: str = "100.00", size: str = "1.0"):
        helper_fake = FakeAsyncClient()
        signer_addr = derive_address_from_private_key(priv_key)
        helper_fake.resolve_trading_signer_address = lambda: signer_addr
        helper_fake.sign_typed_data_with_trading_key = (
            lambda td, include_0x=False: sign_typed_data(priv_key, td, include_0x=True)
        )
        captured = {}

        async def capture_req(method, path, data=None, params=None):
            if path.endswith("/createOrder"):
                captured["create"] = data
                return {"code": "SUCCESS", "data": {"orderId": order_id}}
            return {"code": "SUCCESS", "data": {}}

        helper_fake.make_authenticated_request = capture_req
        helper_client = OrderClient(helper_fake)
        asyncio.run(
            helper_client.create_order(
                CreateOrderParams(
                    contract_id="10000001",
                    price=price,
                    size=size,
                    type=OrderType.LIMIT,
                    side=OrderSide.BUY,
                    client_order_id=f"co-{order_id}",
                ),
                self.metadata,
                Decimal(price),
            )
        )
        true_hash = helper_client.get_cached_order(order_id)["order_hash"]
        create_body = captured["create"]
        sig_hex = create_body["l2Signature"][2:]
        order_dict = {
            "id": order_id,
            "accountId": str(self.fake.account_id),
            "contractId": "10000001",
            "side": "BUY",
            "type": "LIMIT",
            "price": price,
            "size": size,
            "clientOrderId": f"co-{order_id}",
            "expireTime": create_body["expireTime"],
            "l2Nonce": create_body["l2Nonce"],
            "l2ExpireTime": create_body["l2ExpireTime"],
            "l2Value": create_body["l2Value"],
            "l2Size": create_body["l2Size"],
            "l2LimitFee": create_body["l2LimitFee"],
            "signer": signer_addr,
            "l2Signature": {
                "r": "0x" + sig_hex[:64],
                "s": "0x" + sig_hex[64:128],
                "v": "0x" + sig_hex[128:130],
            },
            # Spoofed server orderHash must never be trusted.
            "orderHash": "0x" + "42" * 32,
        }
        return order_dict, true_hash, signer_addr

    def test_get_orders_by_id_verifies_order_hash_zero_trust_and_initial_l2(self):
        secondary_key = "0x5de4111afa1a4b94908f83103eb1f1706367c2e68ca870fc3fb9a804cdab365a"
        evil_key = "0x7c852118294e51e653712a81e05800f419141751be58f605c371e15141b007a6"

        amended_order, true_hash, secondary_addr = self._build_signed_order_fixture(
            secondary_key, "4004"
        )
        amended_order["initialL2"] = {
            "l2Value": amended_order["l2Value"],
            "l2Size": amended_order["l2Size"],
            "l2LimitFee": amended_order["l2LimitFee"],
        }
        amended_order["price"] = "101.50"
        amended_order["size"] = "2.5"
        amended_order["l2Value"] = "253.75"
        amended_order["l2Size"] = "2.5"
        amended_order["l2LimitFee"] = "1"

        evil_order, _, _ = self._build_signed_order_fixture(evil_key, "4005")

        async def fake_request(method, path, data=None, params=None):
            self.fake.calls.append((method, path, data, params))
            if path.endswith("/getOrderById"):
                return {"code": "SUCCESS", "data": [amended_order, evil_order]}
            return {"code": "SUCCESS", "data": {}}

        self.fake.make_authenticated_request = fake_request
        self.client.set_authorized_signers([secondary_addr])

        asyncio.run(self.client.get_orders_by_id(["4004", "4005"]))

        # Order 4004: initialL2 + authorized secondary signer -> recovers true creation digest.
        asyncio.run(
            self.client.amend_order(
                AmendOrderParams(
                    order_id="4004",
                    price="102.00",
                    client_request_id="amend-from-read-1",
                    l2_expire_time=1893456000000,
                ),
                self.metadata,
            )
        )
        self.assertEqual(self.fake.calls[-1][2]["l2OrderHash"], true_hash)
        self.assertEqual(self.fake.calls[-1][2]["size"], "2.5")

        # Order 4005: signed by unauthorized evil_key (even with matching order["signer"]) -> rejected!
        asyncio.run(
            self.client.amend_order(
                AmendOrderParams(
                    order_id="4005",
                    price="102.00",
                    client_request_id="amend-evil-1",
                    l2_expire_time=1893456000000,
                ),
                self.metadata,
            )
        )
        self.assertNotIn("l2OrderHash", self.fake.calls[-1][2])

    def test_create_order_caches_local_order_hash_when_response_omits_hash(self):
        async def fake_request(method, path, data=None, params=None):
            self.fake.calls.append((method, path, data, params))
            if path.endswith("/createOrder"):
                return {"code": "SUCCESS", "data": {"orderId": "5005"}}
            return {"code": "SUCCESS", "data": {}}

        self.fake.make_authenticated_request = fake_request

        asyncio.run(
            self.client.create_order(
                CreateOrderParams(
                    contract_id="10000001",
                    price="100.00",
                    size="1.0",
                    type=OrderType.LIMIT,
                    side=OrderSide.BUY,
                    client_order_id="co-5005",
                ),
                self.metadata,
                Decimal("100.00"),
            )
        )

        asyncio.run(
            self.client.amend_order(
                AmendOrderParams(
                    contract_id="10000001",
                    order_id="5005",
                    price="101.00",
                    size="1.0",
                    client_request_id="amend-local-hash-1",
                    l2_expire_time=1893456000000,
                ),
                self.metadata,
            )
        )
        amend_body = self.fake.calls[-1][2]
        self.assertIn("l2OrderHash", amend_body)
        self.assertTrue(amend_body["l2OrderHash"].startswith("0x"))
        self.assertEqual(len(amend_body["l2OrderHash"]), 66)

    def test_chase_order_auto_calculates_price_bound_from_side_and_best_price(self):
        params = ChaseOrderParams(
            contract_id="10000001",
            order_id="2002",
            side=OrderSide.BUY,
            best_price="100.15",
            client_request_id="chase-auto-buy",
            l2_expire_time=1893456000000,
        )
        asyncio.run(self.client.chase_order(params, self.metadata))

        sign_call = next(call for call in self.fake.calls if call[0] == "sign")
        self.assertEqual(sign_call[1]["message"]["price"], "105100000")
        request = self.fake.calls[-1]
        self.assertEqual(request[2]["l2PriceBound"], "105.1")

        self.fake.calls.clear()
        sell_params = ChaseOrderParams(
            contract_id="10000001",
            order_id="2003",
            side="SELL",
            best_price="100.15",
            price_bound_ratio="0.02",
            client_request_id="chase-auto-sell",
            l2_expire_time=1893456000000,
        )
        asyncio.run(self.client.chase_order(sell_params, self.metadata))
        request = self.fake.calls[-1]
        self.assertEqual(request[2]["l2PriceBound"], "98.2")

    def test_chase_order_validates_bound_or_side_and_best_price(self):
        with self.assertRaisesRegex(ValueError, "l2_price_bound"):
            asyncio.run(
                self.client.chase_order(
                    ChaseOrderParams(contract_id="10000001", order_id="2002"),
                    self.metadata,
                )
            )
        with self.assertRaisesRegex(ValueError, "l2_price_bound"):
            asyncio.run(
                self.client.chase_order(
                    ChaseOrderParams(
                        contract_id="10000001", order_id="2002", side=OrderSide.BUY
                    ),
                    self.metadata,
                )
            )

    def test_partial_amend_reuses_cached_contract_price_size_and_hash(self):
        async def fake_request(method, path, data=None, params=None):
            self.fake.calls.append((method, path, data, params))
            if path.endswith("/createOrder"):
                return {"code": "SUCCESS", "data": {"orderId": "6006"}}
            return {"code": "SUCCESS", "data": {"orderId": "6006", "status": "AMENDMENT_ACCEPTED"}}

        self.fake.make_authenticated_request = fake_request

        asyncio.run(
            self.client.create_order(
                CreateOrderParams(
                    contract_id="10000001",
                    price="100.00",
                    size="1.5",
                    type=OrderType.LIMIT,
                    side=OrderSide.BUY,
                    client_order_id="co-6006",
                ),
                self.metadata,
                Decimal("100.00"),
            )
        )

        # Price-only amend (no contract_id, no size, no l2_order_hash)
        asyncio.run(
            self.client.amend_order(
                AmendOrderParams(order_id="6006", price="101.00"),
                self.metadata,
            )
        )
        amend1 = self.fake.calls[-1][2]
        self.assertEqual(amend1["price"], "101.00")
        self.assertEqual(amend1["size"], "1.5")
        self.assertTrue(amend1["l2OrderHash"].startswith("0x"))

        # Size-only amend immediately after uses the updated cached price "101.00"
        asyncio.run(
            self.client.amend_order(
                AmendOrderParams(order_id="6006", size="2.0"),
                self.metadata,
            )
        )
        amend2 = self.fake.calls[-1][2]
        self.assertEqual(amend2["price"], "101.00")
        self.assertEqual(amend2["size"], "2.0")
        self.assertEqual(amend2["l2OrderHash"], amend1["l2OrderHash"])

        # Chase clears cached price so post-chase partial amends don't reuse a stale price
        asyncio.run(
            self.client.chase_order(
                ChaseOrderParams(order_id="6006", best_price="100.15"),
                self.metadata,
            )
        )
        chase_body = self.fake.calls[-1][2]
        self.assertEqual(chase_body["l2PriceBound"], "105.1")
        self.assertEqual(chase_body["l2OrderHash"], amend1["l2OrderHash"])
        self.assertEqual(self.client.get_cached_order("6006")["price"], "")
        self.assertEqual(self.client.get_cached_order("6006")["size"], "2.0")


if __name__ == "__main__":
    unittest.main()
