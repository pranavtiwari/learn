"""Tests for lesson 08-04: TLS 1.3 HKDF key schedule, PKI chains, handshake.

Certificates use deterministic Schnorr signatures over RFC 3526 Group 14
(2048-bit MODP), so ``trust_roots`` stores CA public keys rather than secrets.
Expected HKDF values come from RFC 5869 Test Case 1 (SHA-256).
"""

import dataclasses
import hashlib
import hmac
import unittest

import tls13
from tls13 import (
    DH_G,
    DH_P,
    DH_Q,
    Certificate,
    application_traffic_secrets,
    certificate_body,
    derive_public_key,
    derive_secret,
    encode_client_hello,
    encode_server_hello,
    finished_mac,
    hkdf_expand,
    hkdf_expand_label,
    hkdf_extract,
    issue_certificate,
    key_iv,
    schnorr_sign,
    schnorr_verify,
    simulate_handshake,
    traffic_secrets,
    verify_chain,
    verify_finished,
)

NOW = 1_700_000_000
ROOT_SECRET = b"root-secret-root-secret-0001"
INTER_SECRET = b"inter-secret-inter-secret-01"
LEAF_SECRET = b"leaf-secret-leaf-secret-0001"
_PK_CACHE: dict[bytes, bytes] = {}


def _pk(secret: bytes) -> bytes:
    if secret not in _PK_CACHE:
        _PK_CACHE[secret] = derive_public_key(secret)
    return _PK_CACHE[secret]


ZERO32 = b"\x00" * 32
EMPTY_HASH = hashlib.sha256(b"").digest()


def build_chain(
    *,
    leaf_not_before=NOW - 100,
    leaf_not_after=NOW + 1000,
    inter_not_before=NOW - 100,
    inter_not_after=NOW + 1000,
    root_not_before=NOW - 100,
    root_not_after=NOW + 1000,
    inter_is_ca=True,
    inter_usage=("cert_sign",),
    root_is_ca=True,
    root_usage=("cert_sign",),
    leaf_usage=("server_auth",),
    leaf_sans=("www.example.com", "*.example.com"),
    root_subject="RootCA",
    inter_subject="InterCA",
    leaf_subject="www.example.com",
):
    root = issue_certificate(
        root_subject, root_subject, (), root_not_before, root_not_after,
        1, root_is_ca, root_usage, ROOT_SECRET, public_key=_pk(ROOT_SECRET),
    )
    inter = issue_certificate(
        inter_subject, root_subject, (), inter_not_before, inter_not_after,
        2, inter_is_ca, inter_usage, ROOT_SECRET, public_key=_pk(INTER_SECRET),
    )
    leaf = issue_certificate(
        leaf_subject, inter_subject, leaf_sans, leaf_not_before, leaf_not_after,
        3, False, leaf_usage, INTER_SECRET, public_key=_pk(LEAF_SECRET),
    )
    return root, inter, leaf


class TestHKDFRFC5869(unittest.TestCase):
    # RFC 5869 Test Case 1 (SHA-256): IKM=0x0b*22, salt=000102..0c,
    # info=f0f1..f9, L=42.
    IKM = bytes.fromhex("0b" * 22)
    SALT = bytes.fromhex("000102030405060708090a0b0c")
    INFO = bytes.fromhex("f0f1f2f3f4f5f6f7f8f9")
    PRK = bytes.fromhex(
        "077709362c2e32df0ddc3f0dc47bba6390b6c73bb50f9c3122ec844ad7c2b3e5"
    )
    OKM = bytes.fromhex(
        "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007"
        "208d5b887185865"
    )

    def test_extract_rfc5869_case1(self):
        self.assertEqual(hkdf_extract(self.SALT, self.IKM), self.PRK)

    def test_expand_rfc5869_case1(self):
        self.assertEqual(hkdf_expand(self.PRK, self.INFO, 42), self.OKM)

    def test_extract_empty_salt_means_zeros(self):
        expected = hmac.new(ZERO32, self.IKM, hashlib.sha256).digest()
        self.assertEqual(hkdf_extract(b"", self.IKM), expected)
        self.assertEqual(hkdf_extract(b"", self.IKM), hkdf_extract(ZERO32, self.IKM))

    def test_expand_zero_length(self):
        self.assertEqual(hkdf_expand(self.PRK, self.INFO, 0), b"")

    def test_expand_negative_and_oversized_length_raises(self):
        with self.assertRaises(ValueError):
            hkdf_expand(self.PRK, self.INFO, -1)
        with self.assertRaises(ValueError):
            hkdf_expand(self.PRK, self.INFO, 255 * 32 + 1)
        self.assertEqual(len(hkdf_expand(self.PRK, self.INFO, 255 * 32)), 8160)

    def test_expand_is_prefix_consistent(self):
        short = hkdf_expand(self.PRK, self.INFO, 16)
        long = hkdf_expand(self.PRK, self.INFO, 64)
        self.assertEqual(long[:16], short)
        self.assertEqual(len(long), 64)

    def test_expand_label_structure(self):
        secret = b"s" * 32
        context = hashlib.sha256(b"transcript").digest()
        got = hkdf_expand_label(secret, "c hs traffic", context, 32)
        info = (
            (32).to_bytes(2, "big")
            + bytes([len(b"tls13 c hs traffic")])
            + b"tls13 c hs traffic"
            + bytes([len(context)])
            + context
        )
        self.assertEqual(got, hkdf_expand(secret, info, 32))
        self.assertEqual(len(got), 32)

    def test_expand_label_deterministic(self):
        a = hkdf_expand_label(b"k" * 32, "key", b"", 16)
        b = hkdf_expand_label(b"k" * 32, "key", b"", 16)
        self.assertEqual(a, b)

    def test_expand_label_differs_by_label_context_and_length(self):
        secret = b"k" * 32
        base = hkdf_expand_label(secret, "key", b"", 16)
        self.assertNotEqual(base, hkdf_expand_label(secret, "iv", b"", 16))
        self.assertNotEqual(base, hkdf_expand_label(secret, "key", b"x", 16))
        self.assertNotEqual(base, hkdf_expand_label(secret, "key", b"", 32)[:16])
        self.assertNotEqual(base, hkdf_expand_label(b"z" * 32, "key", b"", 16))

    def test_expand_label_length_bounds(self):
        with self.assertRaises(ValueError):
            hkdf_expand_label(b"k" * 32, "key", b"", -1)
        with self.assertRaises(ValueError):
            hkdf_expand_label(b"k" * 32, "key", b"", 255 * 32 + 1)

    def test_derive_secret_is_expand_label_32(self):
        secret, th = b"s" * 32, b"t" * 32
        self.assertEqual(
            derive_secret(secret, "c hs traffic", th),
            hkdf_expand_label(secret, "c hs traffic", th, 32),
        )

    def test_derive_secret_bound_to_transcript(self):
        secret = b"s" * 32
        self.assertNotEqual(
            derive_secret(secret, "c hs traffic", b"a" * 32),
            derive_secret(secret, "c hs traffic", b"b" * 32),
        )


class TestTrafficSecrets(unittest.TestCase):
    SHARED = b"shared-secret-shared-secret-00"
    TH = hashlib.sha256(b"ch+sh").digest()

    def _manual_schedule(self):
        early = hkdf_extract(ZERO32, ZERO32)
        derived1 = derive_secret(early, "derived", EMPTY_HASH)
        handshake_secret = hkdf_extract(derived1, self.SHARED)
        derived2 = derive_secret(handshake_secret, "derived", EMPTY_HASH)
        master_secret = hkdf_extract(derived2, ZERO32)
        return handshake_secret, master_secret

    def test_traffic_secrets_client_server_differ(self):
        client, server = traffic_secrets(self.SHARED, self.TH)
        self.assertEqual(len(client), 32)
        self.assertEqual(len(server), 32)
        self.assertNotEqual(client, server)

    def test_traffic_secrets_match_rfc8446_schedule(self):
        hs, _ = self._manual_schedule()
        client, server = traffic_secrets(self.SHARED, self.TH)
        self.assertEqual(client, derive_secret(hs, "c hs traffic", self.TH))
        self.assertEqual(server, derive_secret(hs, "s hs traffic", self.TH))

    def test_traffic_secrets_deterministic_and_transcript_bound(self):
        self.assertEqual(traffic_secrets(self.SHARED, self.TH),
                         traffic_secrets(self.SHARED, self.TH))
        other = traffic_secrets(self.SHARED, b"x" * 32)
        self.assertNotEqual(traffic_secrets(self.SHARED, self.TH)[0], other[0])

    def test_application_traffic_secrets_use_distinct_master_prk(self):
        hs, ms = self._manual_schedule()
        self.assertNotEqual(hs, ms)
        client, server = application_traffic_secrets(self.SHARED, self.TH)
        self.assertEqual(len(client), 32)
        self.assertEqual(len(server), 32)
        self.assertNotEqual(client, server)
        self.assertEqual(client, derive_secret(ms, "c ap traffic", self.TH))
        self.assertEqual(server, derive_secret(ms, "s ap traffic", self.TH))
        # Must NOT reuse handshake_secret as PRK.
        self.assertNotEqual(client, derive_secret(hs, "c ap traffic", self.TH))
        self.assertNotEqual(client, traffic_secrets(self.SHARED, self.TH)[0])

    def test_key_iv_lengths_and_values(self):
        ts = b"t" * 32
        key, iv = key_iv(ts)
        self.assertEqual(len(key), 16)
        self.assertEqual(len(iv), 12)
        self.assertNotEqual(key, iv + b"\x00" * 4)
        self.assertEqual(key, hkdf_expand_label(ts, "key", b"", 16))
        self.assertEqual(iv, hkdf_expand_label(ts, "iv", b"", 12))
        ckey, civ = key_iv(b"u" * 32)
        self.assertNotEqual((key, iv), (ckey, civ))

    def test_finished_mac_and_verify(self):
        ts = b"t" * 32
        mac = finished_mac(ts, self.TH)
        fk = hkdf_expand_label(ts, "finished", b"", 32)
        self.assertEqual(mac, hmac.new(fk, self.TH, hashlib.sha256).digest())
        self.assertTrue(verify_finished(ts, self.TH, mac))
        self.assertFalse(verify_finished(ts, b"x" * 32, mac))
        self.assertFalse(verify_finished(b"u" * 32, self.TH, mac))
        self.assertFalse(verify_finished(ts, self.TH, b"\x00" * 32))
        self.assertFalse(verify_finished(ts, self.TH, mac[:-1]))


class TestSchnorrSignatures(unittest.TestCase):
    def test_group14_constants(self):
        self.assertEqual(DH_G, 2)
        self.assertEqual(DH_Q, (DH_P - 1) // 2)
        self.assertEqual(DH_P.bit_length(), 2048)

    def test_sign_and_verify_roundtrip(self):
        msg = b"certificate-body-payload"
        sig = schnorr_sign(ROOT_SECRET, msg)
        self.assertEqual(len(_pk(ROOT_SECRET)), 256)
        self.assertEqual(len(sig), 512)
        self.assertEqual(sig, schnorr_sign(ROOT_SECRET, msg))  # deterministic
        self.assertTrue(schnorr_verify(_pk(ROOT_SECRET), msg, sig))

    def test_verify_rejects_wrong_key_msg_and_malformed_inputs(self):
        msg = b"hello"
        sig = schnorr_sign(ROOT_SECRET, msg)
        self.assertFalse(schnorr_verify(_pk(INTER_SECRET), msg, sig))
        self.assertFalse(schnorr_verify(_pk(ROOT_SECRET), b"tampered", sig))
        self.assertFalse(schnorr_verify(_pk(ROOT_SECRET), msg, b"\x00" * 512))
        self.assertFalse(schnorr_verify(_pk(ROOT_SECRET), msg, sig[:-1]))
        self.assertFalse(schnorr_verify(b"", msg, sig))
        # Reject small-subgroup public key (p - 1).
        self.assertFalse(schnorr_verify((DH_P - 1).to_bytes(256, "big"), msg, sig))

    def test_empty_secret_rejected(self):
        with self.assertRaises(ValueError):
            derive_public_key(b"")
        with self.assertRaises(ValueError):
            schnorr_sign(b"", b"msg")


class TestCertificates(unittest.TestCase):
    def test_issue_and_body_excludes_signature(self):
        root, inter, leaf = build_chain()
        body = certificate_body(leaf)
        self.assertIsInstance(body, bytes)
        unsigned = dataclasses.replace(leaf, signature=b"")
        self.assertEqual(body, certificate_body(unsigned))
        self.assertTrue(schnorr_verify(_pk(INTER_SECRET), body, leaf.signature))
        self.assertTrue(schnorr_verify(_pk(ROOT_SECRET), certificate_body(root), root.signature))
        self.assertEqual(leaf.public_key, _pk(LEAF_SECRET))

    def test_body_deterministic_and_field_sensitive(self):
        _, _, leaf = build_chain()
        self.assertEqual(certificate_body(leaf), certificate_body(leaf))
        changed = dataclasses.replace(leaf, subject="evil.example.com")
        self.assertNotEqual(certificate_body(leaf), certificate_body(changed))
        changed2 = dataclasses.replace(leaf, serial=99)
        self.assertNotEqual(certificate_body(leaf), certificate_body(changed2))
        changed3 = dataclasses.replace(leaf, public_key=_pk(ROOT_SECRET))
        self.assertNotEqual(certificate_body(leaf), certificate_body(changed3))

    def test_issue_converts_sequences(self):
        cert = issue_certificate(
            "a.example.com", "RootCA", ["a.example.com"], 0, 10, 7,
            False, ["server_auth"], ROOT_SECRET, public_key=_pk(LEAF_SECRET),
        )
        self.assertEqual(cert.san_dns, ("a.example.com",))
        self.assertEqual(cert.key_usage, frozenset({"server_auth"}))
        self.assertEqual(cert.public_key, _pk(LEAF_SECRET))
        self.assertEqual(len(cert.signature), 512)


class TestVerifyChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root, cls.inter, cls.leaf = build_chain()
        cls.trust = {"RootCA": _pk(ROOT_SECRET)}
        cls.chain = [cls.inter, cls.root]

    def verify(self, leaf=None, chain=None, trust=None, hostname="www.example.com", now=NOW, **kw):
        return verify_chain(
            leaf if leaf is not None else self.leaf,
            self.chain if chain is None else chain,
            self.trust if trust is None else trust,
            hostname, now, **kw,
        )

    def test_three_tier_valid(self):
        result = self.verify()
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(result.errors, ())

    def test_valid_without_root_cert_supplied(self):
        result = self.verify(chain=[self.inter])
        self.assertTrue(result.ok, result.errors)

    def test_valid_with_intermediate_pk_in_trust_map(self):
        trust = {"RootCA": _pk(ROOT_SECRET), "InterCA": _pk(INTER_SECRET)}
        self.assertTrue(self.verify(trust=trust).ok)

    def test_forged_leaf_under_intermediate_fails_even_with_root_only_trust(self):
        attacker_secret = b"attacker-secret-attacker-secret-01"
        forged_leaf = issue_certificate(
            "www.example.com", "InterCA", ("www.example.com",),
            NOW - 10, NOW + 1000, 999, False, ("server_auth",),
            attacker_secret, public_key=derive_public_key(attacker_secret),
        )
        result = self.verify(leaf=forged_leaf)
        self.assertFalse(result.ok)
        self.assertIn("bad-signature:www.example.com", result.errors)

    def test_expired_leaf(self):
        _, _, leaf = build_chain(leaf_not_after=NOW - 1)
        result = self.verify(leaf=leaf)
        self.assertFalse(result.ok)
        self.assertIn("expired:www.example.com", result.errors)

    def test_not_yet_valid_intermediate(self):
        _, inter, _ = build_chain(inter_not_before=NOW + 100)
        result = self.verify(chain=[inter, self.root])
        self.assertFalse(result.ok)
        self.assertIn("not-yet-valid:InterCA", result.errors)

    def test_expired_root(self):
        root, _, _ = build_chain(root_not_after=NOW - 1)
        result = self.verify(chain=[self.inter, root])
        self.assertIn("expired:RootCA", result.errors)

    def test_validity_bounds_inclusive(self):
        _, _, leaf = build_chain(leaf_not_before=NOW, leaf_not_after=NOW)
        self.assertTrue(self.verify(leaf=leaf, now=NOW).ok)

    def test_inverted_validity_window_rejected(self):
        _, _, leaf = build_chain(leaf_not_before=NOW + 50, leaf_not_after=NOW - 50)
        result = self.verify(leaf=leaf, now=NOW)
        self.assertFalse(result.ok)
        self.assertIn("invalid-validity:www.example.com", result.errors)

    def test_untrusted_root_pk_absent(self):
        result = self.verify(trust={})
        self.assertFalse(result.ok)
        self.assertIn("untrusted-root:RootCA", result.errors)

    def test_untrusted_root_wrong_pk_is_bad_signature_not_ok(self):
        wrong_pk = derive_public_key(b"wrong-secret-wrong-secret-0")
        result = self.verify(trust={"RootCA": wrong_pk})
        self.assertFalse(result.ok)
        self.assertTrue(any(e.startswith("bad-signature:") for e in result.errors))

    def test_self_signed_leaf_not_in_trust(self):
        leaf = issue_certificate(
            "lonely.example.com", "lonely.example.com", ("lonely.example.com",),
            NOW - 10, NOW + 1000, 9, False, ("server_auth",),
            LEAF_SECRET, public_key=_pk(LEAF_SECRET),
        )
        result = verify_chain(leaf, [], self.trust, "lonely.example.com", NOW)
        self.assertFalse(result.ok)
        self.assertIn("untrusted-root:lonely.example.com", result.errors)

    def test_broken_chain_missing_intermediate_no_double_error(self):
        result = self.verify(chain=[])
        self.assertFalse(result.ok)
        self.assertEqual(result.errors, ("broken-chain:www.example.com",))
        self.assertNotIn("chain-too-long", result.errors)

    def test_intermediate_not_ca(self):
        _, inter, _ = build_chain(inter_is_ca=False)
        result = self.verify(chain=[inter, self.root])
        self.assertIn("not-ca:InterCA", result.errors)

    def test_root_not_ca(self):
        root, _, _ = build_chain(root_is_ca=False)
        result = self.verify(chain=[self.inter, root])
        self.assertIn("not-ca:RootCA", result.errors)

    def test_ca_missing_cert_sign(self):
        _, inter, _ = build_chain(inter_usage=("server_auth",))
        result = self.verify(chain=[inter, self.root])
        self.assertIn("missing-usage:InterCA:cert_sign", result.errors)
        root2, _, _ = build_chain(root_usage=())
        result2 = self.verify(chain=[self.inter, root2])
        self.assertIn("missing-usage:RootCA:cert_sign", result2.errors)

    def test_leaf_missing_server_auth(self):
        _, _, leaf = build_chain(leaf_usage=("client_auth",))
        result = self.verify(leaf=leaf)
        self.assertIn("missing-usage:www.example.com:server_auth", result.errors)
        result2 = self.verify(leaf=leaf, required_usage="client_auth")
        self.assertNotIn("missing-usage:www.example.com:client_auth", result2.errors)

    def test_tampered_leaf_body_bad_signature(self):
        tampered = dataclasses.replace(self.leaf, subject="evil.example.com")
        result = verify_chain(tampered, self.chain, self.trust, "www.example.com", NOW)
        self.assertIn("bad-signature:evil.example.com", result.errors)

    def test_tampered_intermediate_body_bad_signature(self):
        tampered = dataclasses.replace(self.inter, serial=12345)
        result = self.verify(chain=[tampered, self.root])
        self.assertIn("bad-signature:InterCA", result.errors)

    def test_tampered_signature_bytes(self):
        bad = dataclasses.replace(self.leaf, signature=b"\x00" * 512)
        result = verify_chain(bad, self.chain, self.trust, "www.example.com", NOW)
        self.assertIn("bad-signature:www.example.com", result.errors)

    def test_hostname_exact_and_wildcard(self):
        self.assertTrue(self.verify(hostname="www.example.com").ok)
        self.assertTrue(self.verify(hostname="api.example.com").ok)
        self.assertTrue(self.verify(hostname="WWW.EXAMPLE.COM").ok)

    def test_hostname_negatives(self):
        for host in ("a.b.example.com", "example.com", "evil.com",
                     "www.example.com.evil.com", "wwexample.com", "", "*.example.com"):
            with self.subTest(host=host):
                result = self.verify(hostname=host)
                self.assertFalse(result.ok)
                self.assertIn("hostname-mismatch", result.errors)

    def test_degenerate_wildcards_and_empty_san_rejected(self):
        for bad_san, host in (
            ("*.com", "evil.com"),
            ("*.", "a."),
            ("", ""),
            ("*.a.*.com", "x.a.y.com"),
            ("*.example.com", "*.example.com"),
        ):
            with self.subTest(san=bad_san, host=host):
                leaf = issue_certificate(
                    "bad.example.com", "InterCA", (bad_san,),
                    NOW - 10, NOW + 1000, 77, False, ("server_auth",),
                    INTER_SECRET, public_key=_pk(LEAF_SECRET),
                )
                result = self.verify(leaf=leaf, hostname=host)
                self.assertFalse(result.ok)
                self.assertIn("hostname-mismatch", result.errors)

    def test_hostname_error_reported_last(self):
        _, _, leaf = build_chain(leaf_not_after=NOW - 1)
        result = self.verify(leaf=leaf, hostname="nope.invalid")
        self.assertEqual(result.errors[-1], "hostname-mismatch")
        self.assertIn("expired:www.example.com", result.errors)

    def test_ca_cycle_detected_without_chain_too_long(self):
        s1 = b"cycle-secret-1-cycle-secret-1-01"
        s2 = b"cycle-secret-2-cycle-secret-2-02"
        pk1 = derive_public_key(s1)
        pk2 = derive_public_key(s2)
        ca1 = issue_certificate(
            "CycleCA1", "CycleCA2", (), NOW - 10, NOW + 1000, 11,
            True, ("cert_sign",), s2, public_key=pk1,
        )
        ca2 = issue_certificate(
            "CycleCA2", "CycleCA1", (), NOW - 10, NOW + 1000, 12,
            True, ("cert_sign",), s1, public_key=pk2,
        )
        leaf = issue_certificate(
            "cycle.example.com", "CycleCA1", ("cycle.example.com",),
            NOW - 10, NOW + 1000, 13, False, ("server_auth",),
            s1, public_key=_pk(LEAF_SECRET),
        )
        result = verify_chain(leaf, [ca1, ca2], self.trust, "cycle.example.com", NOW)
        self.assertFalse(result.ok)
        self.assertIn("chain-cycle:CycleCA1", result.errors)
        self.assertNotIn("chain-too-long", result.errors)

    def test_chain_too_long(self):
        # A 15-CA daisy chain reaching from leaf -> CA15 -> CA14 -> ... -> CA1 -> CA0.
        certs = []
        prev_subject, prev_secret = "CA0", b"secret-0" * 4
        for i in range(1, 16):
            cur_secret = f"secret-{i}".encode().ljust(32, b"x")
            certs.append(issue_certificate(
                f"CA{i}", prev_subject, (), NOW - 10, NOW + 1000, i,
                True, ("cert_sign",), prev_secret,
                public_key=derive_public_key(cur_secret),
            ))
            prev_subject, prev_secret = f"CA{i}", cur_secret
        leaf = issue_certificate(
            "deep.example.com", "CA15", ("deep.example.com",), NOW - 10,
            NOW + 1000, 99, False, ("server_auth",),
            prev_secret, public_key=_pk(LEAF_SECRET),
        )
        chain = list(reversed(certs))
        result = verify_chain(leaf, chain, {}, "deep.example.com", NOW)
        self.assertIn("chain-too-long", result.errors)


class TestHandshakeEncoding(unittest.TestCase):
    def test_client_hello_format(self):
        rnd = bytes(range(32))
        ch = encode_client_hello(rnd)
        self.assertEqual(ch[:2], b"\x03\x04")
        self.assertEqual(ch[2:34], rnd)
        self.assertEqual(int.from_bytes(ch[34:36], "big"), 2)
        self.assertEqual(int.from_bytes(ch[36:38], "big"), 0x1301)
        self.assertEqual(int.from_bytes(ch[38:40], "big"), 0x1302)
        self.assertEqual(len(ch), 40)

    def test_client_hello_validates_random_length(self):
        for bad in (b"", b"x" * 31, b"x" * 33):
            with self.assertRaises(ValueError):
                encode_client_hello(bad)

    def test_server_hello_format_and_cipher_validation(self):
        rnd = b"r" * 32
        sh = encode_server_hello(rnd, 0x1302)
        self.assertEqual(sh, b"\x03\x04" + rnd + (0x1302).to_bytes(2, "big"))
        for bad_cipher in (0x1303, 0x0000, -1):
            with self.assertRaises(ValueError):
                encode_server_hello(rnd, bad_cipher)
        with self.assertRaises(ValueError):
            encode_server_hello(b"short", 0x1301)


class TestHandshakeSimulation(unittest.TestCase):
    CR = b"c" * 32
    SR = b"s" * 32
    SHARED = b"shared-secret-shared-secret-00"

    def test_happy_path_verified_and_deterministic(self):
        result = simulate_handshake(self.CR, self.SR, self.SHARED)
        self.assertTrue(result.verified)
        again = simulate_handshake(self.CR, self.SR, self.SHARED)
        self.assertEqual(result, again)

    def test_happy_path_matches_manual_recompute(self):
        result = simulate_handshake(self.CR, self.SR, self.SHARED)
        ch = encode_client_hello(self.CR)
        sh = encode_server_hello(self.SR, 0x1301)
        th = hashlib.sha256(ch + sh).digest()
        self.assertEqual(result.transcript_hash, th)
        ct, st = traffic_secrets(self.SHARED, th)
        self.assertEqual(result.client_traffic, ct)
        self.assertEqual(result.server_traffic, st)
        self.assertEqual(result.server_finished, finished_mac(st, th))
        key, iv = key_iv(ct)
        self.assertEqual(result.client_key, key)
        self.assertEqual(result.client_iv, iv)
        self.assertEqual((len(result.client_key), len(result.client_iv)), (16, 12))
        self.assertTrue(verify_finished(st, th, result.server_finished))

    def test_mitm_tamper_cipher_byte_breaks_finished(self):
        def tamper(sh: bytes) -> bytes:
            return sh[:-1] + bytes([sh[-1] ^ 0x03])

        result = simulate_handshake(self.CR, self.SR, self.SHARED, tamper)
        self.assertFalse(result.verified)
        ch = encode_client_hello(self.CR)
        sh_seen = tamper(encode_server_hello(self.SR, 0x1301))
        client_th = hashlib.sha256(ch + sh_seen).digest()
        self.assertNotEqual(result.transcript_hash, client_th)
        ct_client, _ = traffic_secrets(self.SHARED, client_th)
        self.assertEqual(result.client_key, key_iv(ct_client)[0])
        self.assertNotEqual(result.client_key, key_iv(result.client_traffic)[0])

    def test_mitm_tamper_random_breaks_finished(self):
        def tamper(sh: bytes) -> bytes:
            return sh[:10] + bytes([sh[10] ^ 0xFF]) + sh[11:]

        result = simulate_handshake(self.CR, self.SR, self.SHARED, tamper)
        self.assertFalse(result.verified)

    def test_wrong_shared_secret_finished_mismatch(self):
        result = simulate_handshake(self.CR, self.SR, self.SHARED)
        th = result.transcript_hash
        wrong_client, wrong_server = traffic_secrets(b"wrong-secret-wrong-secret-000", th)
        self.assertFalse(verify_finished(wrong_server, th, result.server_finished))
        self.assertFalse(verify_finished(wrong_client, th, result.server_finished))
        self.assertTrue(verify_finished(result.server_traffic, th, result.server_finished))

    def test_different_randoms_change_transcript_and_keys(self):
        a = simulate_handshake(self.CR, self.SR, self.SHARED)
        b = simulate_handshake(b"d" * 32, self.SR, self.SHARED)
        self.assertNotEqual(a.transcript_hash, b.transcript_hash)
        self.assertNotEqual(a.client_key, b.client_key)
        self.assertTrue(a.verified and b.verified)

    def test_simulate_validates_random_lengths(self):
        with self.assertRaises(ValueError):
            simulate_handshake(b"short", self.SR, self.SHARED)
        with self.assertRaises(ValueError):
            simulate_handshake(self.CR, b"short", self.SHARED)


if __name__ == "__main__":
    unittest.main()
