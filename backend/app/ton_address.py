"""Каноническая нормализация TON-адресов: raw `wc:hex` и base64(url) -> `wc:hex64`.
CRC16-XMODEM обязателен. bounceable/non-bounceable/testnet-флаг эквивалентны."""
from __future__ import annotations
import base64

class AddressError(ValueError):
    pass

def crc16_xmodem(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if (crc & 0x8000) else (crc << 1)
            crc &= 0xFFFF
    return crc

def normalize_address(addr: str) -> str:
    if not isinstance(addr, str):
        raise AddressError("address must be a string")
    a = addr.strip()
    if ":" in a:
        wc_s, h = a.split(":", 1)
        try:
            wc = int(wc_s)
        except ValueError:
            raise AddressError("bad workchain")
        if wc not in (-1, 0) or len(h) != 64 or any(c not in "0123456789abcdefABCDEF" for c in h):
            raise AddressError("bad raw address")
        return f"{wc}:{h.lower()}"
    b64 = a.replace("-", "+").replace("_", "/")
    b64 += "=" * (-len(b64) % 4)
    try:
        raw = base64.b64decode(b64, validate=True)
    except Exception:
        raise AddressError("bad base64")
    if len(raw) != 36:
        raise AddressError("bad address length")
    if (raw[0] & 0x7F) not in (0x11, 0x51):
        raise AddressError("bad address tag")
    if crc16_xmodem(raw[:34]) != int.from_bytes(raw[34:36], "big"):
        raise AddressError("address CRC mismatch")
    wc = int.from_bytes(raw[1:2], "big", signed=True)
    return f"{wc}:{raw[2:34].hex()}"

def addr_eq(a, b) -> bool:
    try:
        return normalize_address(a) == normalize_address(b)
    except AddressError:
        return False
