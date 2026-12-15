import math
import unittest

from pubkey_merkle import (
    DH_P,
    MerkleTree,
    dh_generate_keypair,
    dh_shared_secret,
    merkle_leaf_hash,
    merkle_node_hash,
    schnorr_keygen,
    schnorr_sign,
    schnorr_verify,
    verify_merkle_proof,
)


class TestPublicKeyAndMerkle(unittest.TestCase):
    def test_diffie_hellman_agreement_and_validation(self) -> None:
        a_priv, a_pub = dh_generate_keypair()
        b_priv, b_pub = dh_generate_keypair()

        alice_secret = dh_shared_secret(a_priv, b_pub)
        bob_secret = dh_shared_secret(b_priv, a_pub)
        self.assertEqual(len(alice_secret), 32)
        self.assertEqual(alice_secret, bob_secret)

        # Fresh ephemeral sessions yield distinct keys
        c_priv, c_pub = dh_generate_keypair()
        self.assertNotEqual(
            dh_shared_secret(a_priv, c_pub),
            alice_secret,
        )

        # Reject trivial / invalid peer public keys (small-subgroup / confinement defense)
        for bad_pub in [-1, 0, 1, DH_P - 1, DH_P, DH_P + 5]:
            with self.assertRaises(ValueError):
                dh_shared_secret(a_priv, bad_pub)

    def test_schnorr_signatures(self) -> None:
        priv, pub = schnorr_keygen()
        msg = b"release-artifact:v1.4.2:sha256=deadbeef"

        sig1 = schnorr_sign(priv, msg)
        sig2 = schnorr_sign(priv, msg)
        self.assertEqual(sig1, sig2, "Schnorr signing should be deterministic")
        self.assertTrue(schnorr_verify(pub, msg, sig1))

        # Tampered message, signature components, or wrong public key must fail
        self.assertFalse(schnorr_verify(pub, b"release-artifact:v1.4.3:sha256=deadbeef", sig1))
        self.assertFalse(schnorr_verify(pub, msg, (sig1[0] + 1, sig1[1])))
        self.assertFalse(schnorr_verify(pub, msg, (sig1[0], sig1[1] + 1)))
        self.assertFalse(schnorr_verify(pub, msg, (1, sig1[1])))

        _, other_pub = schnorr_keygen()
        self.assertFalse(schnorr_verify(other_pub, msg, sig1))

    def test_merkle_tree_proofs_and_domain_separation(self) -> None:
        empty = MerkleTree([])
        self.assertEqual(empty.root, b"")
        self.assertFalse(verify_merkle_proof(b"x", [], empty.root))

        for count in [1, 2, 3, 4, 5, 7, 8]:
            leaves = [f"tx-{i}".encode() for i in range(count)]
            tree = MerkleTree(leaves)
            expected_len = 0 if count == 1 else math.ceil(math.log2(count))

            for idx, leaf in enumerate(leaves):
                proof = tree.proof(idx)
                self.assertEqual(len(proof), expected_len)
                self.assertTrue(verify_merkle_proof(leaf, proof, tree.root))
                self.assertFalse(verify_merkle_proof(leaf + b"-tamper", proof, tree.root))
                if proof:
                    bad_sib = bytes([proof[0][0][0] ^ 1]) + proof[0][0][1:]
                    self.assertFalse(
                        verify_merkle_proof(leaf, [(bad_sib, proof[0][1])] + proof[1:], tree.root)
                    )
                    if idx == 0:
                        flipped_side = "L" if proof[0][1] == "R" else "R"
                        self.assertFalse(
                            verify_merkle_proof(leaf, [(proof[0][0], flipped_side)] + proof[1:], tree.root)
                        )

        # Second-preimage attack test: passing left_hash || right_hash as a forged leaf
        # with the sibling above it MUST fail because leaves use 0x00 and nodes use 0x01.
        leaves = [b"a", b"b", b"c", b"d"]
        tree = MerkleTree(leaves)
        h_a = merkle_leaf_hash(b"a")
        h_b = merkle_leaf_hash(b"b")
        h_cd = merkle_node_hash(merkle_leaf_hash(b"c"), merkle_leaf_hash(b"d"))
        forged_leaf = h_a + h_b
        self.assertFalse(
            verify_merkle_proof(forged_leaf, [(h_cd, "R")], tree.root),
            "Domain separation failed: internal node concatenation forged as leaf!",
        )


if __name__ == "__main__":
    unittest.main()
