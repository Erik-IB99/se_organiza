import base64
import hmac
import secrets
import struct
import time
from hashlib import sha1
from urllib.parse import quote, urlencode


def generate_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode('ascii').rstrip('=')


def _normalize_secret(secret):
    secret = (secret or '').strip().replace(' ', '').upper()
    padding = '=' * ((8 - len(secret) % 8) % 8)
    return secret + padding


def _totp_code(secret, counter, digits=6):
    key = base64.b32decode(_normalize_secret(secret), casefold=True)
    msg = struct.pack('>Q', counter)
    digest = hmac.new(key, msg, sha1).digest()
    offset = digest[-1] & 0x0F
    token = struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(token % (10 ** digits)).zfill(digits)


def verify_totp(secret, code, now=None, step=30, window=1):
    code = ''.join(ch for ch in str(code or '') if ch.isdigit())
    if len(code) != 6 or not secret:
        return False

    timestamp = int(time.time() if now is None else now)
    counter = timestamp // step
    for offset in range(-window, window + 1):
        expected = _totp_code(secret, counter + offset)
        if hmac.compare_digest(expected, code):
            return True
    return False


def provisioning_uri(secret, username, issuer='SE Organiza'):
    label = f'{issuer}:{username}'
    query = urlencode({
        'secret': secret,
        'issuer': issuer,
        'algorithm': 'SHA1',
        'digits': '6',
        'period': '30',
    })
    return f'otpauth://totp/{quote(label)}?{query}'
