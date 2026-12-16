"""Lesson 08-07 grading suite: sandbox, lockfile, attestation, STRIDE."""

from __future__ import annotations

import hashlib
import hmac
import os
import unittest

from supplychain import (
    Architecture,
    AttestationError,
    Capabilities,
    Component,
    DataFlow,
    PermissionDenied,
    Threat,
    build_provenance,
    canonical_json,
    kind_of,
    run_plugin,
    sha256_digest,
    sign_attestation,
    stride_threats,
    unmitigated_threats,
    verify_attestation,
    verify_lockfile,
    verify_provenance,
)


def _integrity(data: bytes) -> str:
    return "sha256-" + sha256_digest(data)


class TestCapabilitiesDefaults(unittest.TestCase):
    def test_defaults_deny_everything(self):
        def plugin(ctx):
            ctx.read_file("/data/file")

        with self.assertRaises(PermissionDenied):
            run_plugin(plugin, Capabilities(), fs={"/data/file": b"x"})

    def test_default_write_denied(self):
        with self.assertRaises(PermissionDenied):
            run_plugin(lambda ctx: ctx.write_file("/data/out", b"x"), Capabilities())

    def test_default_network_denied(self):
        with self.assertRaises(PermissionDenied):
            run_plugin(lambda ctx: ctx.fetch("https://example.com/"), Capabilities())

    def test_default_subprocess_denied(self):
        with self.assertRaises(PermissionDenied):
            run_plugin(lambda ctx: ctx.run_command(("echo", "hi")), Capabilities())

    def test_default_env_denied(self):
        with self.assertRaises(PermissionDenied):
            run_plugin(lambda ctx: ctx.get_env("PATH"), Capabilities())

    def test_permission_denied_is_permission_error(self):
        self.assertTrue(issubclass(PermissionDenied, PermissionError))

    def test_capabilities_frozen(self):
        caps = Capabilities()
        with self.assertRaises(Exception):
            caps.network = True  # type: ignore[misc]


class TestFilesystemPrefixes(unittest.TestCase):
    FS = {
        "/data": b"exact",
        "/data/file.txt": b"sub",
        "/data-evil/x": b"evil",
        "/other": b"other",
    }

    def _read(self, caps, path):
        return run_plugin(lambda ctx: ctx.read_file(path), caps, fs=self.FS)[0]

    def test_exact_prefix_path_allowed(self):
        caps = Capabilities(filesystem_read=frozenset({"/data"}))
        self.assertEqual(self._read(caps, "/data"), b"exact")

    def test_subdir_under_prefix_allowed(self):
        caps = Capabilities(filesystem_read=frozenset({"/data"}))
        self.assertEqual(self._read(caps, "/data/file.txt"), b"sub")

    def test_sibling_prefix_trick_denied(self):
        caps = Capabilities(filesystem_read=frozenset({"/data"}))
        with self.assertRaises(PermissionDenied):
            self._read(caps, "/data-evil/x")

    def test_unrelated_path_denied(self):
        caps = Capabilities(filesystem_read=frozenset({"/data"}))
        with self.assertRaises(PermissionDenied):
            self._read(caps, "/other")

    def test_trailing_slash_prefix_allows_subdir(self):
        caps = Capabilities(filesystem_read=frozenset({"/data/"}))
        self.assertEqual(self._read(caps, "/data/file.txt"), b"sub")

    def test_root_prefix_matches_all(self):
        caps = Capabilities(filesystem_read=frozenset({"/"}))
        self.assertEqual(self._read(caps, "/other"), b"other")
        self.assertEqual(self._read(caps, "/data-evil/x"), b"evil")

    def test_file_path_prefix_exact_only(self):
        caps = Capabilities(filesystem_read=frozenset({"/data/file.txt"}))
        self.assertEqual(self._read(caps, "/data/file.txt"), b"sub")
        with self.assertRaises(PermissionDenied):
            self._read(caps, "/data/file.txt.bak")

    def test_missing_allowed_file_raises_filenotfound(self):
        caps = Capabilities(filesystem_read=frozenset({"/data"}))
        with self.assertRaises(FileNotFoundError):
            self._read(caps, "/data/missing")

    def test_missing_denied_path_raises_permission_first(self):
        caps = Capabilities(filesystem_read=frozenset({"/data"}))
        with self.assertRaises(PermissionDenied):
            self._read(caps, "/nope/missing")

    def test_write_allowed_returns_writes_dict(self):
        caps = Capabilities(filesystem_write=frozenset({"/out"}))

        def plugin(ctx):
            ctx.write_file("/out/a.bin", b"A")
            ctx.write_file("/out/sub/b.bin", b"B")
            return "done"

        result, writes = run_plugin(plugin, caps)
        self.assertEqual(result, "done")
        self.assertEqual(writes, {"/out/a.bin": b"A", "/out/sub/b.bin": b"B"})

    def test_write_sibling_trick_denied(self):
        caps = Capabilities(filesystem_write=frozenset({"/out"}))
        with self.assertRaises(PermissionDenied):
            run_plugin(lambda ctx: ctx.write_file("/out-evil/x", b"x"), caps)

    def test_denied_write_propagates_after_prior_side_effects(self):
        seen: list[str] = []
        caps = Capabilities(
            filesystem_read=frozenset({"/data"}),
            filesystem_write=frozenset({"/out"}),
        )

        def plugin(ctx):
            seen.append(ctx.read_file("/data/file.txt").decode())
            ctx.write_file("/out/ok", b"ok")
            ctx.write_file("/secret", b"no")

        with self.assertRaises(PermissionDenied):
            run_plugin(plugin, caps, fs=self.FS)
        self.assertEqual(seen, ["sub"])

    def test_empty_prefix_empty_path_and_traversal_denied(self):
        with self.assertRaises(PermissionDenied):
            self._read(Capabilities(filesystem_read=frozenset({""})), "/other")
        with self.assertRaises(PermissionDenied):
            self._read(Capabilities(filesystem_read=frozenset({"/data"})), "")
        with self.assertRaises(PermissionDenied):
            self._read(Capabilities(filesystem_read=frozenset({"/data"})), "data/file.txt")
        with self.assertRaises(PermissionDenied):
            self._read(Capabilities(filesystem_read=frozenset({"/data"})), "/data/../other")
        # Normalized path inside allowed prefix is still permitted.
        fs = {"/data/sub/../file.txt": b"ok"}
        res, _ = run_plugin(
            lambda ctx: ctx.read_file("/data/sub/../file.txt"),
            Capabilities(filesystem_read=frozenset({"/data"})),
            fs=fs,
        )
        self.assertEqual(res, b"ok")


class TestFetch(unittest.TestCase):
    def test_fetch_with_injected_fetcher(self):
        caps = Capabilities(network=True, allowed_hosts=frozenset({"example.com"}))
        result, _ = run_plugin(
            lambda ctx: ctx.fetch("https://example.com/page"),
            caps,
            fetcher=lambda url: b"bytes-for:" + url.encode(),
        )
        self.assertEqual(result, b"bytes-for:https://example.com/page")

    def test_fetch_without_fetcher_returns_empty(self):
        caps = Capabilities(network=True)
        result, _ = run_plugin(lambda ctx: ctx.fetch("https://a.b/c"), caps)
        self.assertEqual(result, b"")

    def test_fetch_disallowed_host_denied(self):
        caps = Capabilities(network=True, allowed_hosts=frozenset({"example.com"}))
        with self.assertRaises(PermissionDenied):
            run_plugin(
                lambda ctx: ctx.fetch("https://evil.example.net/x"),
                caps,
                fetcher=lambda url: b"x",
            )

    def test_fetch_network_off_denied_even_for_allowed_host(self):
        caps = Capabilities(network=False, allowed_hosts=frozenset({"example.com"}))
        with self.assertRaises(PermissionDenied):
            run_plugin(lambda ctx: ctx.fetch("https://example.com/x"), caps)

    def test_fetch_any_host_when_allowed_hosts_none(self):
        caps = Capabilities(network=True, allowed_hosts=None)
        result, _ = run_plugin(
            lambda ctx: ctx.fetch("https://anything.example/x"),
            caps,
            fetcher=lambda url: b"ok",
        )
        self.assertEqual(result, b"ok")

    def test_fetch_host_with_port_matches_bare_host(self):
        caps = Capabilities(network=True, allowed_hosts=frozenset({"example.com"}))
        result, _ = run_plugin(
            lambda ctx: ctx.fetch("https://example.com:8443/x"),
            caps,
            fetcher=lambda url: b"ok",
        )
        self.assertEqual(result, b"ok")

    def test_fetch_rejects_non_http_schemes_and_missing_host(self):
        caps = Capabilities(network=True, allowed_hosts=None)
        for bad_url in ("file:///etc/passwd", "gopher://127.0.0.1/", "ftp://example.com/a", "https:///nohost"):
            with self.subTest(url=bad_url):
                with self.assertRaises(PermissionDenied):
                    run_plugin(lambda ctx, u=bad_url: ctx.fetch(u), caps)

    def test_fetch_allowed_hosts_case_insensitive(self):
        caps = Capabilities(network=True, allowed_hosts=frozenset({"Example.COM"}))
        result, _ = run_plugin(
            lambda ctx: ctx.fetch("https://example.com/x"),
            caps,
            fetcher=lambda _u: b"ok",
        )
        self.assertEqual(result, b"ok")


class TestRunCommand(unittest.TestCase):
    def test_allowed_command_returns_tuple_without_spawning(self):
        caps = Capabilities(subprocess=True, allowed_commands=frozenset({"echo"}))
        result, _ = run_plugin(lambda ctx: ctx.run_command(["echo", "hi"]), caps)
        self.assertEqual(result, ("echo", "hi"))

    def test_disallowed_command_denied(self):
        caps = Capabilities(subprocess=True, allowed_commands=frozenset({"echo"}))
        with self.assertRaises(PermissionDenied):
            run_plugin(lambda ctx: ctx.run_command(("rm", "-rf", "/")), caps)

    def test_any_command_when_allowlist_none(self):
        caps = Capabilities(subprocess=True, allowed_commands=None)
        result, _ = run_plugin(lambda ctx: ctx.run_command(("whatever", "x")), caps)
        self.assertEqual(result, ("whatever", "x"))

    def test_subprocess_flag_off_denies_even_allowlisted(self):
        caps = Capabilities(subprocess=False, allowed_commands=frozenset({"echo"}))
        with self.assertRaises(PermissionDenied):
            run_plugin(lambda ctx: ctx.run_command(("echo",)), caps)

    def test_empty_argv_denied(self):
        caps = Capabilities(subprocess=True)
        with self.assertRaises(PermissionDenied):
            run_plugin(lambda ctx: ctx.run_command(()), caps)

    def test_bare_str_or_bytes_argv_rejected(self):
        caps = Capabilities(subprocess=True, allowed_commands=None)
        with self.assertRaises(TypeError):
            run_plugin(lambda ctx: ctx.run_command("echo hi"), caps)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            run_plugin(lambda ctx: ctx.run_command(b"echo"), caps)  # type: ignore[arg-type]


class TestGetEnv(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.get("SC_TEST_VAR")
        self._saved_secret = os.environ.get("SC_SECRET")
        os.environ["SC_TEST_VAR"] = "hello"
        os.environ["SC_SECRET"] = "s3cr3t"

    def tearDown(self):
        for key, val in (("SC_TEST_VAR", self._saved), ("SC_SECRET", self._saved_secret)):
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val

    def test_allowlisted_env_returned(self):
        caps = Capabilities(env=frozenset({"SC_TEST_VAR"}))
        result, _ = run_plugin(lambda ctx: ctx.get_env("SC_TEST_VAR"), caps)
        self.assertEqual(result, "hello")

    def test_allowlisted_but_unset_returns_empty(self):
        caps = Capabilities(env=frozenset({"SC_NOT_SET_XYZ"}))
        result, _ = run_plugin(lambda ctx: ctx.get_env("SC_NOT_SET_XYZ"), caps)
        self.assertEqual(result, "")

    def test_non_allowlisted_env_denied_even_if_set(self):
        caps = Capabilities(env=frozenset({"SC_TEST_VAR"}))
        with self.assertRaises(PermissionDenied):
            run_plugin(lambda ctx: ctx.get_env("SC_SECRET"), caps)


class TestLockfile(unittest.TestCase):
    def test_sha256_digest_known_vector(self):
        self.assertEqual(
            sha256_digest(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )
        self.assertEqual(sha256_digest(b""), hashlib.sha256(b"").hexdigest())

    def test_ok_lockfile(self):
        lock = {"pkg": {"integrity": _integrity(b"data"), "version": "1.0"}}
        self.assertEqual(verify_lockfile(lock, {"pkg": b"data"}), [])

    def test_empty_everything_ok(self):
        self.assertEqual(verify_lockfile({}, {}), [])

    def test_missing_artifact(self):
        lock = {"pkg": {"integrity": _integrity(b"data")}}
        self.assertEqual(verify_lockfile(lock, {}), ["missing:pkg"])

    def test_digest_mismatch(self):
        lock = {"pkg": {"integrity": _integrity(b"data")}}
        self.assertEqual(
            verify_lockfile(lock, {"pkg": b"tampered"}), ["digest-mismatch:pkg"]
        )

    def test_malformed_integrity(self):
        lock = {"pkg": {"integrity": "md5-deadbeef"}}
        self.assertEqual(
            verify_lockfile(lock, {"pkg": b"data"}), ["malformed-integrity:pkg"]
        )

    def test_missing_integrity_key_is_malformed(self):
        lock = {"pkg": {"version": "1.0"}}
        self.assertEqual(
            verify_lockfile(lock, {"pkg": b"data"}), ["malformed-integrity:pkg"]
        )

    def test_malformed_sha256_hex_variants(self):
        good = sha256_digest(b"data")
        for bad_integrity in (
            "sha256-xyz",
            "sha256-" + good.upper(),
            "sha256-" + good[:-1],
            "sha256-",
        ):
            with self.subTest(integrity=bad_integrity):
                lock = {"pkg": {"integrity": bad_integrity}}
                self.assertEqual(
                    verify_lockfile(lock, {"pkg": b"data"}),
                    ["malformed-integrity:pkg"],
                )

    def test_unlocked_artifact(self):
        self.assertEqual(verify_lockfile({}, {"extra": b"x"}), ["unlocked:extra"])

    def test_missing_checked_before_malformed(self):
        lock = {"pkg": {"integrity": "bogus"}}
        self.assertEqual(verify_lockfile(lock, {}), ["missing:pkg"])

    def test_combined_errors_sorted(self):
        lock = {
            "a-missing": {"integrity": _integrity(b"a")},
            "b-mismatch": {"integrity": _integrity(b"b")},
            "c-malformed": {"integrity": "nope"},
        }
        artifacts = {"b-mismatch": b"evil", "c-malformed": b"c", "z-extra": b"z"}
        self.assertEqual(
            verify_lockfile(lock, artifacts),
            [
                "digest-mismatch:b-mismatch",
                "malformed-integrity:c-malformed",
                "missing:a-missing",
                "unlocked:z-extra",
            ],
        )


class TestAttestation(unittest.TestCase):
    KEY = b"test-signing-key"

    def _provenance(self):
        return build_provenance(
            "app.tar",
            sha256_digest(b"app-bytes"),
            "builder-1",
            {"pkg:z": sha256_digest(b"z"), "pkg:a": sha256_digest(b"a")},
        )

    def test_build_provenance_structure(self):
        prov = self._provenance()
        self.assertEqual(prov["_type"], "https://slsa.dev/provenance/v0.2")
        self.assertEqual(
            prov["subject"],
            [{"name": "app.tar", "digest": {"sha256": sha256_digest(b"app-bytes")}}],
        )
        self.assertEqual(prov["builder"], {"id": "builder-1"})
        self.assertEqual(prov["invocation"], {"configSource": {}, "parameters": {}})
        # materials sorted by uri regardless of input order
        self.assertEqual(
            prov["materials"],
            [
                {"uri": "pkg:a", "digest": {"sha256": sha256_digest(b"a")}},
                {"uri": "pkg:z", "digest": {"sha256": sha256_digest(b"z")}},
            ],
        )

    def test_canonical_json_sorted_compact(self):
        self.assertEqual(canonical_json({"b": 1, "a": 2}), b'{"a":2,"b":1}')

    def test_sign_verify_roundtrip(self):
        prov = self._provenance()
        token = sign_attestation(prov, self.KEY)
        parts = token.split(".")
        self.assertEqual(len(parts), 2)
        self.assertEqual(len(parts[1]), 64)  # hex HMAC-SHA256
        int(parts[1], 16)  # parses as hex
        self.assertEqual(verify_attestation(token, self.KEY), prov)

    def test_tampered_payload_rejected(self):
        token = sign_attestation(self._provenance(), self.KEY)
        b64, sig = token.split(".")
        flipped = ("A" if b64[0] != "A" else "B") + b64[1:]
        with self.assertRaises(AttestationError):
            verify_attestation(f"{flipped}.{sig}", self.KEY)

    def test_tampered_signature_rejected(self):
        token = sign_attestation(self._provenance(), self.KEY)
        b64, sig = token.split(".")
        bad_sig = ("0" if sig[0] != "0" else "1") + sig[1:]
        with self.assertRaises(AttestationError):
            verify_attestation(f"{b64}.{bad_sig}", self.KEY)

    def test_wrong_key_rejected(self):
        token = sign_attestation(self._provenance(), self.KEY)
        with self.assertRaises(AttestationError):
            verify_attestation(token, b"other-key")

    def test_malformed_tokens_rejected(self):
        for bad in ("nodot", "a.b.c", "", ".", "!!!.abc"):
            with self.assertRaises(AttestationError, msg=bad):
                verify_attestation(bad, self.KEY)

    def test_non_b64url_characters_rejected_even_with_valid_hmac(self):
        import base64

        raw = canonical_json(self._provenance())
        std_b64_with_pad = base64.b64encode(raw).decode("ascii") + "=="
        # Force an invalid base64url char (+, /, =, or !) with a valid HMAC over decoded bytes
        bad_payload = std_b64_with_pad.replace("-", "+").replace("_", "/")
        if "+" not in bad_payload and "=" not in bad_payload:
            bad_payload = bad_payload + "!"
        sig = hmac.new(self.KEY, raw, hashlib.sha256).hexdigest()
        with self.assertRaises(AttestationError):
            verify_attestation(f"{bad_payload}.{sig}", self.KEY)

    def test_attestation_error_is_value_error(self):
        self.assertTrue(issubclass(AttestationError, ValueError))


class TestVerifyProvenance(unittest.TestCase):
    def _artifacts(self):
        return {
            "app.tar": b"app-bytes",
            "pkg:a": b"a",
            "pkg:z": b"z",
        }

    def _prov(self):
        return build_provenance(
            "app.tar",
            sha256_digest(b"app-bytes"),
            "builder-1",
            {"pkg:z": sha256_digest(b"z"), "pkg:a": sha256_digest(b"a")},
        )

    def test_ok(self):
        self.assertEqual(verify_provenance(self._prov(), self._artifacts()), [])

    def test_subject_mismatch(self):
        arts = self._artifacts()
        arts["app.tar"] = b"evil"
        self.assertEqual(
            verify_provenance(self._prov(), arts), ["subject-mismatch:app.tar"]
        )

    def test_subject_missing(self):
        arts = self._artifacts()
        del arts["app.tar"]
        self.assertEqual(
            verify_provenance(self._prov(), arts), ["subject-missing:app.tar"]
        )

    def test_material_mismatch(self):
        arts = self._artifacts()
        arts["pkg:a"] = b"evil"
        self.assertEqual(
            verify_provenance(self._prov(), arts), ["material-mismatch:pkg:a"]
        )

    def test_material_missing(self):
        arts = self._artifacts()
        del arts["pkg:z"]
        self.assertEqual(
            verify_provenance(self._prov(), arts), ["material-missing:pkg:z"]
        )

    def test_multiple_errors_sorted(self):
        arts = self._artifacts()
        arts["app.tar"] = b"evil"
        del arts["pkg:z"]
        self.assertEqual(
            verify_provenance(self._prov(), arts),
            ["material-missing:pkg:z", "subject-mismatch:app.tar"],
        )

    def test_rejects_invalid_type_empty_subject_and_empty_entries(self):
        arts = self._artifacts()
        bad_type = self._prov()
        bad_type["_type"] = "https://evil.example/v1"
        self.assertTrue(verify_provenance(bad_type, arts))

        empty_subj = self._prov()
        empty_subj["subject"] = []
        self.assertTrue(verify_provenance(empty_subj, arts))

        missing_subj = self._prov()
        del missing_subj["subject"]
        self.assertTrue(verify_provenance(missing_subj, arts))

        empty_name = self._prov()
        empty_name["subject"] = [{"name": "", "digest": {"sha256": sha256_digest(b"app-bytes")}}]
        self.assertTrue(verify_provenance(empty_name, arts))

        empty_digest = self._prov()
        empty_digest["subject"] = [{"name": "app.tar", "digest": {"sha256": ""}}]
        self.assertTrue(verify_provenance(empty_digest, arts))

        empty_mat_uri = self._prov()
        empty_mat_uri["materials"].append({"uri": "", "digest": {"sha256": sha256_digest(b"a")}})
        self.assertTrue(verify_provenance(empty_mat_uri, arts))

        empty_mat_digest = self._prov()
        empty_mat_digest["materials"].append({"uri": "pkg:a", "digest": {}})
        self.assertTrue(verify_provenance(empty_mat_digest, arts))


def _fixture_arch() -> Architecture:
    """Architecture exercising every STRIDE category exactly as documented.

    flows:
      0 internet -> edge    (Spoofing dmz, DoS)
      1 edge -> core        (Spoofing internal)
      2 core -> store       (internal only: nothing)
      3 core -> audit       (internal only: nothing; gives core a log trail)
      4 store -> edge       (Spoofing dmz, Information Disclosure)
      5 internet -> console (Spoofing internal, Elevation of Privilege)
      6 internet -> store   (Spoofing internal, Tampering)
    Repudiation: edge (api; incoming, but no outgoing flow to a log).
    """
    return Architecture(
        components={
            "internet": "external",
            "edge": "api",
            "core": "service",
            "store": "db",
            "audit": "log",
            "console": "admin",
        },
        flows=[
            DataFlow("internet", "edge", "request"),
            DataFlow("edge", "core", "request"),
            DataFlow("core", "store", "record"),
            DataFlow("core", "audit", "event"),
            DataFlow("store", "edge", "credential token"),
            DataFlow("internet", "console", "request"),
            DataFlow("internet", "store", "bulk import"),
        ],
        boundaries={
            "dmz": {"edge"},
            "internal": {"core", "store", "audit", "console"},
        },
    )


class TestStride(unittest.TestCase):
    def test_exact_threat_list(self):
        threats = stride_threats(_fixture_arch())
        got = [(t.category, t.element, t.flow_index) for t in threats]
        self.assertEqual(
            got,
            [
                ("Spoofing", "edge", 0),
                ("Spoofing", "core", 1),
                ("Spoofing", "edge", 4),
                ("Spoofing", "console", 5),
                ("Spoofing", "store", 6),
                ("Tampering", "store", 6),
                ("Repudiation", "edge", None),
                ("Information Disclosure", "edge", 4),
                ("Denial of Service", "edge", 0),
                ("Elevation of Privilege", "console", 5),
            ],
        )
        for t in threats:
            self.assertTrue(t.description)

    def test_at_least_one_of_each_category(self):
        cats = {t.category for t in stride_threats(_fixture_arch())}
        self.assertEqual(
            cats,
            {
                "Spoofing",
                "Tampering",
                "Repudiation",
                "Information Disclosure",
                "Denial of Service",
                "Elevation of Privilege",
            },
        )

    def test_boundary_internal_flows_produce_nothing(self):
        threats = stride_threats(_fixture_arch())
        self.assertFalse(any(t.flow_index in (2, 3) for t in threats))

    def test_empty_architecture_no_threats(self):
        arch = Architecture(components={"a": "service"}, flows=[], boundaries={})
        self.assertEqual(stride_threats(arch), [])

    def test_admin_to_admin_no_elevation(self):
        arch = Architecture(
            components={"a": "admin", "b": "admin"},
            flows=[DataFlow("a", "b")],
            boundaries={},
        )
        self.assertEqual(stride_threats(arch), [])

    def test_sensitive_data_case_insensitive(self):
        arch = Architecture(
            components={"svc": "service", "out": "external", "lg": "log"},
            flows=[
                DataFlow("svc", "lg", "event"),
                DataFlow("svc", "out", "User PASSWORD=hunter2"),
            ],
            boundaries={"internal": {"svc", "lg"}},
        )
        threats = stride_threats(arch)
        self.assertEqual(
            [(t.category, t.element, t.flow_index) for t in threats],
            [("Information Disclosure", "out", 1)],
        )

    def test_unknown_flow_endpoint_rejected(self):
        with self.assertRaises(ValueError):
            Architecture(
                components={"a": "service"},
                flows=[DataFlow("a", "ghost")],
                boundaries={},
            )

    def test_unknown_boundary_member_rejected(self):
        with self.assertRaises(ValueError):
            Architecture(
                components={"a": "service"},
                flows=[],
                boundaries={"b": {"ghost"}},
            )

    def test_kind_of_helpers(self):
        arch = _fixture_arch()
        self.assertEqual(arch.kind_of("edge"), "api")
        self.assertEqual(kind_of(arch, "store"), "db")

    def test_component_and_threat_dataclasses(self):
        comp = Component("edge", "api")
        self.assertEqual((comp.name, comp.kind), ("edge", "api"))
        threat = Threat("Spoofing", "edge", 0, "desc")
        with self.assertRaises(Exception):
            threat.element = "x"  # type: ignore[misc]

    def test_unmitigated_filtering(self):
        threats = stride_threats(_fixture_arch())
        mit = {("Spoofing", "edge"): "mTLS at dmz", ("Repudiation", "edge"): "logging"}
        kept = unmitigated_threats(threats, mit)
        got = [(t.category, t.element, t.flow_index) for t in kept]
        self.assertNotIn(("Spoofing", "edge", 0), got)
        self.assertNotIn(("Spoofing", "edge", 4), got)
        self.assertNotIn(("Repudiation", "edge", None), got)
        # other edge threats remain: filtering is per (category, element)
        self.assertIn(("Information Disclosure", "edge", 4), got)
        self.assertIn(("Denial of Service", "edge", 0), got)
        self.assertEqual(len(kept), len(threats) - 3)

    def test_unmitigated_empty_mitigations_keeps_all(self):
        threats = stride_threats(_fixture_arch())
        self.assertEqual(unmitigated_threats(threats, {}), threats)


if __name__ == "__main__":
    unittest.main()
