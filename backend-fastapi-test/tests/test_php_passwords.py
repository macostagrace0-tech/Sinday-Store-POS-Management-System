import os
from pathlib import Path
import shutil
import subprocess

import pytest

from app.core.passwords import verify_php_password

SYNTHETIC_PASSWORD = "synthetic-only-password-for-PHP-compatibility"
PHP_EXECUTABLE = (
    os.getenv("PHP_EXECUTABLE")
    or shutil.which("php")
    or (
        r"C:\xampp\php\php.exe"
        if Path(r"C:\xampp\php\php.exe").is_file()
        else None
    )
)


@pytest.mark.parametrize(
    ("algorithm", "constant"),
    [
        ("default", "PASSWORD_DEFAULT"),
        ("argon2i", "PASSWORD_ARGON2I"),
        ("argon2id", "PASSWORD_ARGON2ID"),
    ],
)
def test_python_verifies_synthetic_php_generated_hashes(algorithm, constant):
    if PHP_EXECUTABLE is None:
        pytest.skip("PHP CLI is not installed; synthetic hash interop unavailable.")

    php_code = (
        f'if (!defined("{constant}")) {{ exit(77); }} '
        f'echo password_hash("{SYNTHETIC_PASSWORD}", {constant});'
    )
    result = subprocess.run(
        [PHP_EXECUTABLE, "-r", php_code],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode == 77:
        pytest.skip(f"The local PHP runtime does not support {algorithm}.")

    assert result.returncode == 0
    synthetic_hash = result.stdout.strip()
    assert synthetic_hash
    assert verify_php_password(SYNTHETIC_PASSWORD, synthetic_hash)
    assert not verify_php_password("wrong synthetic password", synthetic_hash)
