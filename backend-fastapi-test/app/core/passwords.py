import bcrypt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_argon2_hasher = PasswordHasher()


def verify_php_password(password: str, stored_hash: object) -> bool:
    if not isinstance(stored_hash, str):
        return False

    try:
        encoded_hash = stored_hash.encode("ascii")
        password_bytes = password.encode("utf-8")
    except (AttributeError, UnicodeEncodeError):
        return False

    if stored_hash.startswith(("$2a$", "$2b$", "$2y$")):
        try:
            return bcrypt.checkpw(password_bytes[:72], encoded_hash)
        except (TypeError, ValueError):
            return False

    if stored_hash.startswith(("$argon2i$", "$argon2id$")):
        try:
            return _argon2_hasher.verify(stored_hash, password)
        except (InvalidHashError, VerificationError, TypeError, ValueError):
            return False

    return False
