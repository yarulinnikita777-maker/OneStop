import unittest
from app.ton_address import normalize_address, addr_eq, AddressError

class TonAddressTests(unittest.TestCase):
    RAW = "0:" + "ab" * 32
    def test_raw_lowercase_idempotent(self):
        self.assertEqual(normalize_address(self.RAW), self.RAW)
    def test_raw_uppercase_normalized(self):
        self.assertEqual(normalize_address("0:" + "AB" * 32), self.RAW)
    def test_garbage_rejected(self):
        for bad in ["", "hello", "0:xyz", "0:" + "00" * 31, "!!!!" * 12, None, 42, "7:" + "ab" * 32]:
            with self.assertRaises(AddressError):
                normalize_address(bad)
    def test_addr_eq_case_insensitive(self):
        self.assertTrue(addr_eq(self.RAW, "0:" + "AB" * 32))
        self.assertFalse(addr_eq(self.RAW, "0:" + "cd" * 32))
