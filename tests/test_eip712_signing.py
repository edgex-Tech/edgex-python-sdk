"""
Unit tests for the v2 EIP-712 signing helpers.
"""

import unittest

from edgex_sdk.internal.eip712 import (
    AMEND_ORDER_PARAMS_TYPE,
    AMEND_ORDER_PARAMS_V1_TYPE,
    EIP712_DOMAIN_TYPE,
    build_eip712_domain,
    derive_address_from_private_key,
    hash_typed_data,
    keccak256_bytes,
    parse_bytes32,
    sign_typed_data,
)


class TestEip712Signing(unittest.TestCase):
    def setUp(self):
        self.private_key_hex = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        self.typed_data = {
            "types": {
                "EIP712Domain": [
                    {"name": "name", "type": "string"},
                    {"name": "version", "type": "string"},
                    {"name": "chainId", "type": "uint256"},
                    {"name": "verifyingContract", "type": "address"},
                ],
                "Message": [
                    {"name": "value", "type": "uint256"},
                ],
            },
            "primaryType": "Message",
            "domain": build_eip712_domain("EdgeX", "1", "33431", "0x1ae109ea449cfe0bed08bfe8911e968a49a919b1"),
            "message": {"value": "1"},
        }

    def test_derive_address_from_private_key(self):
        address = derive_address_from_private_key(self.private_key_hex)
        self.assertTrue(address.startswith("0x"))
        self.assertEqual(len(address), 42)

    def test_sign_typed_data(self):
        signature = sign_typed_data(self.private_key_hex, self.typed_data)
        self.assertFalse(signature.startswith("0x"))
        self.assertEqual(len(signature), 130)
        int(signature, 16)

    def test_sign_typed_data_with_0x_prefix(self):
        signature = sign_typed_data(self.private_key_hex, self.typed_data, include_0x=True)
        self.assertTrue(signature.startswith("0x"))
        self.assertEqual(len(signature), 132)
        int(signature[2:], 16)

    def test_sign_amend_order_params_with_and_without_order_hash(self):
        signer = derive_address_from_private_key(self.private_key_hex)
        domain = build_eip712_domain("EdgeX", "1", "33431", "0x1ae109ea449cfe0bed08bfe8911e968a49a919b1")
        base_msg = {
            "accountId": "10001",
            "orderId": "2002",
            "clientRequestIdHash": keccak256_bytes(b"amend-request-1"),
            "operation": 1,
            "price": "101500000",
            "size": "3250",
            "triggerPrice": "0",
            "triggerPriceType": 0,
            "nonce": "42",
            "expirationTimestamp": "1893456000",
            "signer": signer,
        }
        v2_typed = {
            "types": {
                "EIP712Domain": EIP712_DOMAIN_TYPE,
                "AmendOrderParams": AMEND_ORDER_PARAMS_TYPE,
            },
            "primaryType": "AmendOrderParams",
            "domain": domain,
            "message": {**base_msg, "orderHash": parse_bytes32("0x" + "1a" * 32)},
        }
        v1_typed = {
            "types": {
                "EIP712Domain": EIP712_DOMAIN_TYPE,
                "AmendOrderParams": AMEND_ORDER_PARAMS_V1_TYPE,
            },
            "primaryType": "AmendOrderParams",
            "domain": domain,
            "message": base_msg,
        }
        sig_v2 = sign_typed_data(self.private_key_hex, v2_typed)
        sig_v1 = sign_typed_data(self.private_key_hex, v1_typed)
        self.assertEqual(len(sig_v2), 130)
        self.assertEqual(len(sig_v1), 130)
        self.assertNotEqual(hash_typed_data(v2_typed), hash_typed_data(v1_typed))


if __name__ == "__main__":
    unittest.main()
