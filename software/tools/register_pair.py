"""Register (or re-key) the two keychains as a pair in Firestore.

Writes users/{deviceId} with the token's SHA-256, pair and partner ids, and
prints the plain tokens once: copy each into that keychain's config.py
(DEVICE_TOKEN) and into the phone app's settings.

Emulator:   FIRESTORE_EMULATOR_HOST=localhost:8080 GOOGLE_CLOUD_PROJECT=demo-ldr \
            python register_pair.py
Production: gcloud auth application-default login, then
            GOOGLE_CLOUD_PROJECT=<project-id> python register_pair.py
"""
import argparse
import hashlib
import secrets

import firebase_admin
from firebase_admin import firestore


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pair", default="pair-1")
    ap.add_argument("--a", default="keychain-a")
    ap.add_argument("--b", default="keychain-b")
    ap.add_argument("--a-name", default="A")
    ap.add_argument("--b-name", default="B")
    ap.add_argument("--city-a", default="New York")
    ap.add_argument("--city-b", default="New York")
    ap.add_argument("--token-a", help="reuse a token instead of generating one")
    ap.add_argument("--token-b")
    args = ap.parse_args()

    firebase_admin.initialize_app()
    db = firestore.client()
    tokens = {}
    for me, partner, name, city, tok in (
        (args.a, args.b, args.a_name, args.city_a, args.token_a),
        (args.b, args.a, args.b_name, args.city_b, args.token_b),
    ):
        token = tok or secrets.token_urlsafe(24)
        tokens[me] = token
        db.collection("users").document(me).set({
            "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
            "pair_id": args.pair,
            "partner_id": partner,
            "nickname": name,
            "weather_city": city,
        }, merge=True)
    db.collection("pairs").document(args.pair).set({"members": [args.a, args.b]}, merge=True)

    for device, token in tokens.items():
        print(f"{device}: DEVICE_TOKEN = \"{token}\"")


if __name__ == "__main__":
    main()
