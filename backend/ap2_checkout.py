"""AP2 human-present mandates for Nova's direct, browser-held test credential.

Razorpay hosts instrument authentication. Only a transaction hash goes to its order notes.
"""

import base64
import hashlib
import hmac
import json
import secrets
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field


class Proof(BaseModel):
    model_config = ConfigDict(extra="forbid")
    checkout_jwt: str = Field(min_length=20, max_length=45000)
    checkout_signature: str = Field(min_length=86, max_length=86)
    payment_signature: str = Field(min_length=86, max_length=86)


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def decode(text):
    raw = base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)
    if b64(raw) != text:
        raise ValueError("Noncanonical base64url")
    return raw


def packed(value):
    return b64(json.dumps(value, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode())


def digest(text):
    return b64(hashlib.sha256(text.encode()).digest())


def merchant_key(secret):
    # Deterministic, domain-separated key for this local merchant. Never sent to the client.
    seed = hmac.digest(secret.encode(), b"nova.ap2.merchant.signing.v1", "sha256")
    return ed25519.Ed25519PrivateKey.from_private_bytes(seed)


def browser_key(jwk):
    if set(jwk) != {"kty", "crv", "x", "y"} or jwk["kty"] != "EC" or jwk["crv"] != "P-256":
        raise ValueError("Expected public P-256 key")
    x, y = decode(jwk["x"]), decode(jwk["y"])
    if len(x) != 32 or len(y) != 32:
        raise ValueError("Invalid coordinates")
    return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b"\x04" + x + y)


def facts(user, cart, address):
    from backend.database import paise

    return {
        "customer": digest(user),
        "shipping": digest(address),
        "items": [
            {
                "id": p["id"],
                "quantity": p["quantity"],
                "unit_paise": paise(p["PRICE"]),
                "size": p.get("PRODUCT_SIZE", ""),
            }
            for p in cart["items"]
        ],
        "total": {"currency": "INR", "amount": cart["total_paise"]},
    }


def mandates(token, payload):
    common = {key: payload[key] for key in ("iat", "exp", "jti")}
    checkout = {**common, "vct": "mandate.checkout.1", "checkout_jwt": token, "checkout_hash": digest(token)}
    payment = {
        **common,
        "vct": "mandate.payment.1",
        "transaction_id": digest(token),
        "payment_amount": payload["total"],
        "payee": {"id": "nova", "name": "Nova"},
        "payment_instrument": {
            "id": "razorpay_checkout",
            "type": "hosted_checkout",
            "description": "Razorpay Standard Checkout",
        },
    }
    header = packed({"alg": "ES256", "typ": "JWT"})
    return {key: header + "." + packed(value) for key, value in (("checkout", checkout), ("payment", payment))}


def challenge(secret, user, cart, address, jwk):
    try:
        browser_key(jwk)
    except (ValueError, TypeError, KeyError):
        raise HTTPException(422, "Invalid checkout approval key.")
    now = int(time.time())
    claims = {
        **facts(user, cart, address),
        "iss": "nova",
        "aud": "nova.razorpay",
        "iat": now,
        "exp": now + 900,
        "jti": secrets.token_urlsafe(24),
        "cnf": {"jwk": jwk},
    }
    unsigned = packed({"alg": "EdDSA", "typ": "JWT"}) + "." + packed(claims)
    token = unsigned + "." + b64(merchant_key(secret).sign(unsigned.encode()))
    return {"checkout_jwt": token, **mandates(token, claims)}


def test_buyer_proof(secret, user, cart, address):
    """Local test credential for a synthetic buyer. Signs this exact bag and amount."""
    key = ec.generate_private_key(ec.SECP256R1())
    point = key.public_key().public_numbers()
    public = {"kty": "EC", "crv": "P-256", "x": b64(point.x.to_bytes(32, "big")),
              "y": b64(point.y.to_bytes(32, "big"))}
    approval = challenge(secret, user, cart, address, public)
    signatures = {}
    for name in ("checkout", "payment"):
        signature = key.sign(approval[name].encode(), ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(signature)
        signatures[name + "_signature"] = b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return Proof(checkout_jwt=approval["checkout_jwt"], **signatures)


def verify(secret, user, cart, address, proof, *, accepted_at=None):
    """Reconstruct both JWS inputs. Only a merchant-certified quote and buyer key are accepted."""
    try:
        token = proof["checkout_jwt"]
        header, body, sig = token.split(".")
        merchant_key(secret).public_key().verify(decode(sig), (header + "." + body).encode())
        claims = json.loads(decode(body))
        now = time.time() if accepted_at is None else accepted_at
        if not (claims["iat"] <= now < claims["exp"] and claims["exp"] - claims["iat"] == 900):
            raise ValueError("Expired approval")
        if (
            claims["iss"] != "nova"
            or claims["aud"] != "nova.razorpay"
            or any(claims[k] != v for k, v in facts(user, cart, address).items())
        ):
            raise ValueError("Quote mismatch")
        public = browser_key(claims["cnf"]["jwk"])
        for name, message in mandates(token, claims).items():
            raw = decode(proof[name + "_signature"])
            if len(raw) != 64:
                raise ValueError("Bad signature")
            der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
            public.verify(der, message.encode(), ec.ECDSA(hashes.SHA256()))
        return digest(token)
    except (InvalidSignature, ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(400, "Checkout approval is invalid or expired. Review the current bag again.")
