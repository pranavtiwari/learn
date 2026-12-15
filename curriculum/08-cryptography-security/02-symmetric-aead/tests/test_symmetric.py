import secrets
import unittest

from symmetric import (
    AuthenticationError,
    aead_decrypt,
    aead_encrypt,
    cbc_decrypt,
    cbc_encrypt,
    chacha20_block,
    chacha20_xor,
    feistel_decrypt_block,
    padding_oracle_attack,
    pkcs7_pad,
    pkcs7_unpad,
)


class TestSymmetricAndAEAD(unittest.TestCase):
    def test_pkcs7_pad_unpad(self) -> None:
        for msg in [b"", b"a", b"0123456789abcdef", b"hello world! 12345"]:
            padded = pkcs7_pad(msg, 16)
            self.assertEqual(len(padded) % 16, 0)
            self.assertGreater(len(padded), len(msg))
            self.assertEqual(pkcs7_unpad(padded, 16), msg)

        for bad in [b"", b"short", b"0" * 16, b"0" * 15 + b"\x11", b"0" * 14 + b"\x01\x02"]:
            with self.assertRaises(ValueError):
                pkcs7_unpad(bad, 16)

    def test_cbc_round_trip(self) -> None:
        key = secrets.token_bytes(32)
        iv = secrets.token_bytes(16)
        pt = b"Transfer $1000 to Alice immediately!"
        ct = cbc_encrypt(key, iv, pt)
        self.assertEqual(cbc_decrypt(key, iv, ct), pt)
        self.assertNotEqual(ct, cbc_encrypt(key, secrets.token_bytes(16), pt))

    def test_live_padding_oracle_attack(self) -> None:
        key = secrets.token_bytes(32)

        def oracle(q_iv: bytes, q_ct: bytes) -> bool:
            try:
                cbc_decrypt(key, q_iv, q_ct)
                return True
            except ValueError:
                return False

        # Test partial block, exact 32-byte multiple, and a message ending with \x02
        # to exercise the 0x01 vs 0x02 0x02 disambiguation edge case.
        secrets_to_crack = [
            b"cookie=admin;role=superuser;exp=2099",
            b"0123456789abcdef0123456789abcdef",
            b"tricky-tail-012\x02",
        ]
        for secret in secrets_to_crack:
            iv = secrets.token_bytes(16)
            ct = cbc_encrypt(key, iv, secret)
            recovered = padding_oracle_attack(iv, ct, oracle)
            self.assertEqual(recovered, secret)

    def test_padding_oracle_last_byte_ambiguity_directly(self) -> None:
        # Construct a crafted single-block oracle where D_K(C_1)[14] == 0x02.
        # When attacker tries C'_0[15] = 0x00, D_K(C_1)[15] ^ 0x00 == 0x02,
        # giving valid 0x02 0x02 padding unless byte 14 is perturbed!
        key = b"oracle-ambiguity-test-key-32byte"
        iv = b"\x00" * 16
        # Plaintext block with byte 14 == 0x02 and byte 15 == 0x99 (valid after pkcs7_pad? no, encrypt raw block)
        # Instead, find a secret whose penultimate intermediate byte is 0x02 by setting iv appropriately:
        ct = cbc_encrypt(key, iv, b"A" * 15)  # 1 block: last pt byte is 0x01
        dec = feistel_decrypt_block(key, ct)
        # Choose an IV such that (dec[14] ^ iv2[14]) == 0x02 and (dec[15] ^ iv2[15]) == 0x42
        iv2 = bytearray(iv)
        iv2[14] = dec[14] ^ 0x02
        iv2[15] = dec[15] ^ 0x42
        expected_plain_padded = bytes(d ^ v for d, v in zip(dec, iv2))
        # Ensure expected_plain_padded has valid padding by making it 0x01 at the end:
        iv2[15] = dec[15] ^ 0x01
        expected_plain_padded = bytes(d ^ v for d, v in zip(dec, iv2))
        self.assertEqual(expected_plain_padded[-2:], b"\x02\x01")

        def oracle(q_iv: bytes, q_ct: bytes) -> bool:
            try:
                cbc_decrypt(key, q_iv, q_ct)
                return True
            except ValueError:
                return False

        recovered = padding_oracle_attack(bytes(iv2), ct, oracle)
        self.assertEqual(recovered, expected_plain_padded[:-1])

    def test_chacha20_rfc8439_vectors(self) -> None:
        # RFC 8439 Section 2.3.2
        key = bytes(range(32))
        nonce = bytes.fromhex("000000090000004a00000000")
        expected_block = bytes.fromhex(
            "10f1e7e4d13b5915500fdd1fa32071c4"
            "c7d1f4c733c068030422aa9ac3d46c4e"
            "d2826446079faa0914c2d705d98b02a2"
            "b5129cd1de164eb9cbd083e8a2503c4e"
        )
        self.assertEqual(chacha20_block(key, 1, nonce), expected_block)

        # RFC 8439 Section 2.4.2
        nonce2 = bytes.fromhex("000000000000004a00000000")
        plaintext = (
            b"Ladies and Gentlemen of the class of '99: "
            b"If I could offer you only one tip for the future, "
            b"sunscreen would be it."
        )
        expected_ct = bytes.fromhex(
            "6e2e359a2568f98041ba0728dd0d6981"
            "e97e7aec1d4360c20a27afccfd9fae0b"
            "f91b65c5524733ab8f593dabcd62b357"
            "1639d624e65152ab8f530c359f0861d8"
            "07ca0dbf500d6a6156a38e088a22b65e"
            "52bc514d16ccf806818ce91ab7793736"
            "5af90bbf74a35be6b40b8eedf2785e42"
            "874d"
        )
        ct = chacha20_xor(key, 1, nonce2, plaintext)
        self.assertEqual(ct, expected_ct)
        self.assertEqual(chacha20_xor(key, 1, nonce2, ct), plaintext)

    def test_aead_encrypt_decrypt_and_tamper_detection(self) -> None:
        key = secrets.token_bytes(32)
        nonce = secrets.token_bytes(12)
        aad = b"header:tenant=acme;ver=1"
        pt = b"confidential payload across multiple ChaCha20 blocks " * 3

        ct, tag = aead_encrypt(key, nonce, pt, aad=aad)
        self.assertEqual(aead_decrypt(key, nonce, ct, tag, aad=aad), pt)

        # Empty plaintext with AAD
        ct_empty, tag_empty = aead_encrypt(key, nonce, b"", aad=aad)
        self.assertEqual(aead_decrypt(key, nonce, ct_empty, tag_empty, aad=aad), b"")

        # Tampering with ciphertext, tag, nonce, aad, or key must raise AuthenticationError
        with self.assertRaises(AuthenticationError):
            aead_decrypt(key, nonce, bytes([ct[0] ^ 1]) + ct[1:], tag, aad=aad)
        with self.assertRaises(AuthenticationError):
            aead_decrypt(key, nonce, ct, bytes([tag[0] ^ 1]) + tag[1:], aad=aad)
        with self.assertRaises(AuthenticationError):
            aead_decrypt(key, bytes([nonce[0] ^ 1]) + nonce[1:], ct, tag, aad=aad)
        with self.assertRaises(AuthenticationError):
            aead_decrypt(key, nonce, ct, tag, aad=b"header:tenant=evil;ver=1")
        with self.assertRaises(AuthenticationError):
            aead_decrypt(bytes([key[0] ^ 1]) + key[1:], nonce, ct, tag, aad=aad)

        # Length-prefix framing prevents AAD/ciphertext boundary-shifting ambiguity
        ct1, tag1 = aead_encrypt(key, nonce, b"c", aad=b"ab")
        with self.assertRaises(AuthenticationError):
            aead_decrypt(key, nonce, b"bc", tag1, aad=b"a")
        self.assertEqual(aead_decrypt(key, nonce, ct1, tag1, aad=b"ab"), b"c")


if __name__ == "__main__":
    unittest.main()
