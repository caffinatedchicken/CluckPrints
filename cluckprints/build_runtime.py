# SPDX-License-Identifier: GPL-3.0-or-later
"""Release build/self-test gate; not invoked in normal application startup."""
import ssl
import sys

PYTHON_VERSION = (3, 14, 11)
OPENSSL_MIN = (3, 5, 10)


def validate_versions(python_version, openssl_version):
    if tuple(python_version[:3]) != PYTHON_VERSION:
        raise RuntimeError("The candidate requires pinned CPython 3.14.11.")
    version = tuple(openssl_version[:3])
    if version[:2] != OPENSSL_MIN[:2] or version < OPENSSL_MIN:
        raise RuntimeError("The candidate requires OpenSSL 3.5.10 or newer in the 3.5 LTS series.")


def validate_runtime():
    validate_versions(sys.version_info, ssl.OPENSSL_VERSION_INFO)
    # Construct and check the same standard-library trust context used by HTTPS.
    # No socket, DNS or network request is made.
    context = ssl.create_default_context()
    if not context.check_hostname or context.verify_mode != ssl.CERT_REQUIRED:
        raise RuntimeError("The default TLS context does not verify its peer.")


if __name__ == "__main__":
    validate_runtime()
    print("Release build runtime:", sys.version.split()[0], ssl.OPENSSL_VERSION)
