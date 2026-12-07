from hashlib import pbkdf2_hmac
from hmac import compare_digest
from secrets import token_hex


def hash_password(password):
    salt = token_hex(16)
    return (
        "pbkdf2_sha256$200000$"
        + salt
        + "$"
        + pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200000).hex()
    )


def check_password(password, encoded):
    try:
        kind, iterations, salt, digest = encoded.split("$")
        if kind != "pbkdf2_sha256" or not 10000 <= int(iterations) <= 1000000:
            return False
        actual = pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations)).hex()
        return compare_digest(actual, digest)
    except (ValueError, TypeError):
        return False
