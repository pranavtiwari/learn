import hmac
import unittest

from crypto_primitives import (
    constant_time_compare,
    hash_password,
    hmac_sha256,
    sign_token,
    verify_password,
    verify_token,
)


class TestCryptoPrimitives(unittest.TestCase):
    def test_constant_time_compare(self) -> None:
        self.assertTrue(constant_time_compare(b"", b""))
        self.assertTrue(constant_time_compare(b"secret-tag-123", b"secret-tag-123"))
        self.assertFalse(constant_time_compare(b"aecret-tag-123", b"secret-tag-123"))
        self.assertFalse(constant_time_compare(b"secret-tag-123", b"secret-tag-124"))
        self.assertFalse(constant_time_compare(b"short", b"longer"))

    def test_hmac_sha256_matches_rfc4231_and_stdlib(self) -> None:
        # RFC 4231 Test Case 1
        key1 = bytes.fromhex("0b" * 20)
        data1 = b"Hi There"
        expected1 = "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7"
        self.assertEqual(hmac_sha256(key1, data1).hex(), expected1)

        # RFC 4231 Test Case 6 (key > 64 bytes -> hashed before padding)
        key6 = bytes.fromhex("aa" * 131)
        data6 = b"Test Using Larger Than Block-Size Key - Hash Key First"
        expected6 = "60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54"
        self.assertEqual(hmac_sha256(key6, data6).hex(), expected6)

        # Additional edge keys: empty and exact 64-byte block size
        for key in [b"", b"short", b"k" * 64, b"x" * 200]:
            for msg in [b"", b"hello world", b"\x00\xff" * 50]:
                self.assertEqual(
                    hmac_sha256(key, msg),
                    hmac.new(key, msg, "sha256").digest(),
                )

    def test_password_hashing_and_verification(self) -> None:
        h1 = hash_password("correct horse battery staple", iterations=5_000)
        h2 = hash_password("correct horse battery staple", iterations=5_000)
        self.assertNotEqual(h1, h2, "unique random salts must produce distinct hashes")
        self.assertTrue(h1.startswith("pbkdf2_sha256$5000$"))

        self.assertTrue(verify_password("correct horse battery staple", h1))
        self.assertFalse(verify_password("wrong password", h1))

        # Malformed hashes must fail safely without exceptions
        for bad in ["", "pbkdf2_sha256$100$zz$aa", "sha256$100$aa$bb", "pbkdf2_sha256$0$aa$bb"]:
            self.assertFalse(verify_password("anything", bad))

    def test_sign_and_verify_token(self) -> None:
        secret = b"super-secret-signing-key"
        tok = sign_token({"sub": "user-42", "role": "admin"}, secret, ttl_seconds=600, now=1_000)

        claims = verify_token(tok, secret, now=1_100)
        self.assertIsNotNone(claims)
        assert claims is not None
        self.assertEqual(claims["sub"], "user-42")
        self.assertEqual(claims["role"], "admin")
        self.assertEqual(claims["exp"], 1_600)

        # Expired token must be rejected
        self.assertIsNone(verify_token(tok, secret, now=1_600))
        self.assertIsNone(verify_token(tok, secret, now=2_000))

        # Wrong secret & tampering must be rejected
        self.assertIsNone(verify_token(tok, b"wrong-secret", now=1_100))
        b64_p, b64_s = tok.split(".")
        tampered_sig = b64_p + "." + ("A" if b64_s[0] != "A" else "B") + b64_s[1:]
        self.assertIsNone(verify_token(tampered_sig, secret, now=1_100))
        tampered_payload = ("A" if b64_p[0] != "A" else "B") + b64_p[1:] + "." + b64_s
        self.assertIsNone(verify_token(tampered_payload, secret, now=1_100))

        for bad_tok in ["", "not-a-token", "a.b.c", "!!!.???"]:
            self.assertIsNone(verify_token(bad_tok, secret, now=1_100))


if __name__ == "__main__":
    unittest.main()
