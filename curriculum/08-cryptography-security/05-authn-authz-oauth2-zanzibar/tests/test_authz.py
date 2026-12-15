from __future__ import annotations

import base64
import json
import unittest

import authz
from authz import (
    AlgorithmNotAllowedError,
    ExpiredTokenError,
    ImmatureTokenError,
    InvalidClaimError,
    InvalidSignatureError,
    JWTError,
    MalformedTokenError,
    Tuple,
    Zanzibar,
    b64url_decode,
    b64url_encode,
    code_challenge,
    generate_code_verifier,
    sign_jwt,
    verify_jwt,
    verify_pkce,
)

SECRET = b"test-secret-key-for-hs256-only"
NOW = 1_700_000_000.0


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _header(token: str) -> dict:
    return json.loads(b64url_decode(token.split(".")[0]))


class TestB64Url(unittest.TestCase):
    def test_roundtrip_various_lengths(self):
        for data in (b"", b"f", b"fo", b"foo", b"foob", b"fooba", b"foobar", b"\xfb\xff\xfe\x00\x01"):
            with self.subTest(data=data):
                self.assertEqual(b64url_decode(b64url_encode(data)), data)

    def test_encode_has_no_padding_or_url_unsafe_chars(self):
        enc = b64url_encode(b"\xfb\xff\xfe")
        self.assertNotIn("=", enc)
        self.assertNotIn("+", enc)
        self.assertNotIn("/", enc)

    def test_decode_restores_padding(self):
        # "Zg" is base64url(b"f") with padding stripped.
        self.assertEqual(b64url_decode("Zg"), b"f")
        self.assertEqual(b64url_decode("Zm8"), b"fo")

    def test_decode_rejects_garbage(self):
        with self.assertRaises(ValueError):
            b64url_decode("!!!not-base64!!!")


class TestJWT(unittest.TestCase):
    def test_sign_verify_roundtrip(self):
        claims = {"sub": "alice", "scope": "read", "exp": NOW + 3600}
        token = sign_jwt(claims, SECRET)
        self.assertEqual(len(token.split(".")), 3)
        self.assertEqual(_header(token), {"alg": "HS256", "typ": "JWT"})
        self.assertEqual(verify_jwt(token, SECRET, now=NOW), claims)

    def test_exception_hierarchy(self):
        for exc in (MalformedTokenError, AlgorithmNotAllowedError, InvalidSignatureError,
                    ExpiredTokenError, ImmatureTokenError, InvalidClaimError):
            self.assertTrue(issubclass(exc, JWTError))

    def test_tampered_payload_invalid_signature(self):
        token = sign_jwt({"sub": "alice", "role": "user"}, SECRET)
        head, _payload, sig = token.split(".")
        forged_payload = _b64u(json.dumps({"sub": "alice", "role": "admin"}).encode())
        with self.assertRaises(InvalidSignatureError):
            verify_jwt(f"{head}.{forged_payload}.{sig}", SECRET, now=NOW)

    def test_wrong_secret_invalid_signature(self):
        token = sign_jwt({"sub": "alice"}, SECRET)
        with self.assertRaises(InvalidSignatureError):
            verify_jwt(token, b"the-wrong-secret", now=NOW)

    def test_alg_none_rejected_before_signature(self):
        # Classic alg=none forgery: header says none, signature segment empty.
        header = _b64u(json.dumps({"alg": "none", "typ": "JWT"}).encode())
        payload = _b64u(json.dumps({"sub": "attacker", "exp": NOW + 3600}).encode())
        token = f"{header}.{payload}."
        with self.assertRaises(AlgorithmNotAllowedError):
            verify_jwt(token, SECRET, now=NOW)

    def test_rs256_labelled_token_rejected_by_default_pin(self):
        # Algorithm confusion: token is genuinely HMAC-signed, but its header
        # claims RS256. The default HS256 pin must reject it before any
        # signature check, so an attacker cannot get a verifier that holds an
        # RSA public key to treat that key as an HMAC secret.
        token = sign_jwt({"sub": "alice", "exp": NOW + 3600}, SECRET,
                         extra_headers={"alg": "RS256"})
        self.assertEqual(_header(token)["alg"], "RS256")
        with self.assertRaises(AlgorithmNotAllowedError):
            verify_jwt(token, SECRET, now=NOW)

    def test_extra_headers_merge_and_alg_override(self):
        token = sign_jwt({"sub": "alice"}, SECRET, extra_headers={"kid": "key-1"})
        header = _header(token)
        self.assertEqual(header["kid"], "key-1")
        self.assertEqual(header["alg"], "HS256")

    def test_malformed_two_part_token(self):
        with self.assertRaises(MalformedTokenError):
            verify_jwt("abc.def", SECRET, now=NOW)

    def test_malformed_four_part_and_garbage(self):
        for bad in ("a.b.c.d", "", "!!!.@@@.###", "onlyonepart"):
            with self.subTest(bad=bad):
                with self.assertRaises(MalformedTokenError):
                    verify_jwt(bad, SECRET, now=NOW)

    def test_expired_token(self):
        token = sign_jwt({"sub": "alice", "exp": NOW - 10}, SECRET)
        with self.assertRaises(ExpiredTokenError):
            verify_jwt(token, SECRET, now=NOW)

    def test_exp_boundary_with_leeway(self):
        token = sign_jwt({"sub": "alice", "exp": NOW - 5}, SECRET)
        with self.assertRaises(ExpiredTokenError):
            verify_jwt(token, SECRET, now=NOW)
        self.assertEqual(verify_jwt(token, SECRET, now=NOW, leeway=10)["sub"], "alice")

    def test_immature_token_nbf(self):
        token = sign_jwt({"sub": "alice", "nbf": NOW + 600}, SECRET)
        with self.assertRaises(ImmatureTokenError):
            verify_jwt(token, SECRET, now=NOW)
        # Leeway covering the gap accepts it.
        self.assertEqual(verify_jwt(token, SECRET, now=NOW, leeway=600)["sub"], "alice")

    def test_valid_at_nbf_boundary(self):
        token = sign_jwt({"sub": "alice", "nbf": NOW, "exp": NOW + 60}, SECRET)
        self.assertEqual(verify_jwt(token, SECRET, now=NOW)["sub"], "alice")

    def test_audience_string_match_and_mismatch(self):
        token = sign_jwt({"sub": "alice", "aud": "api://orders", "exp": NOW + 60}, SECRET)
        self.assertEqual(verify_jwt(token, SECRET, now=NOW, audience="api://orders")["sub"], "alice")
        with self.assertRaises(InvalidClaimError):
            verify_jwt(token, SECRET, now=NOW, audience="api://billing")

    def test_audience_list(self):
        token = sign_jwt({"sub": "alice", "aud": ["api://orders", "api://billing"]}, SECRET)
        self.assertEqual(verify_jwt(token, SECRET, now=NOW, audience="api://billing")["sub"], "alice")
        with self.assertRaises(InvalidClaimError):
            verify_jwt(token, SECRET, now=NOW, audience="api://missing")

    def test_audience_required_but_absent(self):
        token = sign_jwt({"sub": "alice"}, SECRET)
        with self.assertRaises(InvalidClaimError):
            verify_jwt(token, SECRET, now=NOW, audience="api://orders")

    def test_issuer_match_and_mismatch(self):
        token = sign_jwt({"sub": "alice", "iss": "https://issuer.example"}, SECRET)
        self.assertEqual(
            verify_jwt(token, SECRET, now=NOW, issuer="https://issuer.example")["sub"], "alice")
        with self.assertRaises(InvalidClaimError):
            verify_jwt(token, SECRET, now=NOW, issuer="https://evil.example")


class TestPKCE(unittest.TestCase):
    def test_rfc7636_appendix_b_vector(self):
        verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        challenge = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
        self.assertEqual(code_challenge(verifier, "S256"), challenge)
        self.assertTrue(verify_pkce(verifier, challenge, "S256"))

    def test_plain_method(self):
        self.assertEqual(code_challenge("some-verifier", "plain"), "some-verifier")
        self.assertTrue(verify_pkce("some-verifier", "some-verifier", "plain"))

    def test_verify_pkce_negative(self):
        challenge = code_challenge("correct-verifier", "S256")
        self.assertFalse(verify_pkce("wrong-verifier", challenge, "S256"))
        self.assertFalse(verify_pkce("some-verifier", "some-verifier", "S256"))

    def test_unknown_method_raises(self):
        with self.assertRaises(ValueError):
            code_challenge("verifier", "S512")

    def test_generate_code_verifier_properties(self):
        import re
        for _ in range(5):
            v = generate_code_verifier()
            self.assertTrue(43 <= len(v) <= 128, v)
            self.assertIsNotNone(re.fullmatch(r"[A-Za-z0-9\-._~]+", v), v)


class TestZanzibar(unittest.TestCase):
    def test_direct_grant_and_deny(self):
        z = Zanzibar()
        self.assertTrue(z.write_tuple("doc:1", "viewer", "alice") >= 1)
        self.assertTrue(z.check("doc:1", "viewer", "alice"))
        self.assertFalse(z.check("doc:1", "viewer", "bob"))
        self.assertFalse(z.check("doc:1", "editor", "alice"))
        self.assertFalse(z.check("doc:2", "viewer", "alice"))

    def test_versions_increment_on_write(self):
        z = Zanzibar()
        self.assertEqual(z.snapshot(), 0)
        v1 = z.write_tuple("doc:1", "viewer", "alice")
        v2 = z.write_tuple("doc:1", "viewer", "bob")
        self.assertEqual((v1, v2), (1, 2))
        self.assertEqual(z.snapshot(), 2)

    def test_tuple_dataclass_frozen(self):
        t = Tuple("doc:1", "viewer", "alice")
        self.assertEqual((t.object, t.relation, t.subject), ("doc:1", "viewer", "alice"))
        with self.assertRaises(Exception):
            t.subject = "mallory"  # frozen dataclass

    def test_nested_group_membership(self):
        z = Zanzibar()
        z.write_tuple("group:eng", "member", "alice")
        z.write_tuple("group:all", "member", "group:eng#member")
        z.write_tuple("doc:1", "viewer", "group:all#member")
        self.assertTrue(z.check("doc:1", "viewer", "alice"))
        self.assertFalse(z.check("doc:1", "viewer", "bob"))
        # Intermediate nodes resolve too, including the userset edge itself.
        self.assertTrue(z.check("group:all", "member", "alice"))
        self.assertTrue(z.check("group:eng", "member", "alice"))

    def test_cycle_groups_terminate_false(self):
        z = Zanzibar()
        z.write_tuple("group:a", "member", "group:b#member")
        z.write_tuple("group:b", "member", "group:a#member")
        z.write_tuple("doc:1", "viewer", "group:a#member")
        # Must terminate (visited set) and deny: alice is in neither group.
        self.assertFalse(z.check("doc:1", "viewer", "alice"))
        self.assertFalse(z.check("group:a", "member", "alice"))

    def test_self_referential_group_with_member(self):
        z = Zanzibar()
        z.write_tuple("group:a", "member", "group:a#member")
        z.write_tuple("group:a", "member", "alice")
        self.assertTrue(z.check("group:a", "member", "alice"))
        self.assertFalse(z.check("group:a", "member", "bob"))

    def test_wildcard_subject_grants_any_user(self):
        z = Zanzibar()
        z.write_tuple("doc:1", "viewer", "*")
        self.assertTrue(z.check("doc:1", "viewer", "alice"))
        self.assertTrue(z.check("doc:1", "viewer", "anyone-at-all"))
        self.assertFalse(z.check("doc:1", "editor", "alice"))

    def test_snapshot_new_enemy(self):
        # The "new enemy" problem: a reader holding an old snapshot must not
        # see a grant written after the snapshot was taken.
        z = Zanzibar()
        z.write_tuple("doc:1", "viewer", "alice")
        snap = z.snapshot()
        z.write_tuple("doc:1", "viewer", "mallory")
        self.assertFalse(z.check("doc:1", "viewer", "mallory", at_version=snap))
        self.assertTrue(z.check("doc:1", "viewer", "alice", at_version=snap))
        self.assertTrue(z.check("doc:1", "viewer", "mallory"))  # head sees it

    def test_snapshot_before_any_write(self):
        z = Zanzibar()
        snap = z.snapshot()
        z.write_tuple("doc:1", "viewer", "alice")
        self.assertFalse(z.check("doc:1", "viewer", "alice", at_version=snap))

    def test_delete_visible_at_head_but_not_old_snapshot(self):
        z = Zanzibar()
        z.write_tuple("doc:1", "viewer", "alice")
        snap = z.snapshot()
        self.assertTrue(z.delete_tuple("doc:1", "viewer", "alice"))
        self.assertFalse(z.check("doc:1", "viewer", "alice"))
        self.assertTrue(z.check("doc:1", "viewer", "alice", at_version=snap))

    def test_delete_non_active_returns_false(self):
        z = Zanzibar()
        self.assertFalse(z.delete_tuple("doc:1", "viewer", "alice"))
        z.write_tuple("doc:1", "viewer", "alice")
        self.assertTrue(z.delete_tuple("doc:1", "viewer", "alice"))
        self.assertFalse(z.delete_tuple("doc:1", "viewer", "alice"))

    def test_rewrite_after_delete(self):
        z = Zanzibar()
        z.write_tuple("doc:1", "viewer", "alice")
        z.delete_tuple("doc:1", "viewer", "alice")
        self.assertFalse(z.check("doc:1", "viewer", "alice"))
        z.write_tuple("doc:1", "viewer", "alice")
        self.assertTrue(z.check("doc:1", "viewer", "alice"))


if __name__ == "__main__":
    unittest.main()
