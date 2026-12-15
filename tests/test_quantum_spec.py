"""Quantum-spec honesty guard (SOTA memo R3/R4, applied 2026-12-15).

The design once claimed a "BitVM2 PQC-gated vault" in which an L1
spend presents an ML-DSA signature verified through BitVM
challenge-response. BitVM2 as built optimistically verifies Groth16
proofs over BN254: it cannot verify an ML-DSA signature, and the
pairing-based layer falls to Shor. These tests pin the correction so
the false mechanism cannot drift back into the normative docs, and
pin the two facts the correction added: the rollup's own ZK proof
system is part of the quantum surface (hash-based only), and the
migration target is named (BIP-360 P2MR, then a SHRINCS leaf).
Historical documents (research/, ADVERSARIAL_REVIEW) may still quote
the old claim; the normative docs may only mention it as corrected.
"""

import os
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")


def read(name):
    with open(os.path.join(ROOT, name)) as fh:
        return fh.read()


SPEC = read("QUANTUM_WRAP_SPEC.md")
WHITEPAPER = read("WHITEPAPER.md")
RISKS = read("RISKS.md")
ARCHITECTURE = read("ARCHITECTURE.md")
ROADMAP = read("ROADMAP.md")


class TestBitvm2ClaimCorrected(unittest.TestCase):
    def test_no_normative_doc_claims_bitvm2_ml_dsa_gate(self):
        # The old mechanism stated as fact, in any normative doc.
        for name, text in (("QUANTUM_WRAP_SPEC.md", SPEC),
                           ("WHITEPAPER.md", WHITEPAPER),
                           ("RISKS.md", RISKS),
                           ("ARCHITECTURE.md", ARCHITECTURE)):
            self.assertNotIn("BitVM2 PQC-gated vault (research)", text, name)
            self.assertNotIn(
                "must present\n  a valid ML-DSA signature, verified "
                "optimistically", text, name)
            self.assertNotIn("BitVM2-anchored", text, name)

    def test_spec_states_why_the_old_mechanism_does_not_exist(self):
        self.assertIn("That mechanism does not exist", SPEC)
        self.assertIn("Groth16", SPEC)
        self.assertIn("BN254", SPEC)
        self.assertIn("cannot verify an ML-DSA signature", SPEC)

    def test_hash_based_research_item_carries_its_measured_cost(self):
        self.assertIn("Hash-based proof verification for vault release",
                      SPEC)
        self.assertIn("3.93 MvB", SPEC)
        self.assertIn("ruled out as a per-vault gate", SPEC)


class TestProofSystemIsQuantumSurface(unittest.TestCase):
    def test_spec_requires_hash_based_proofs(self):
        self.assertIn("Hash-based only (STARK/FRI)", SPEC)
        self.assertIn("forged lock proof could mint unbacked qBTC", SPEC)

    def test_architecture_repeats_the_requirement(self):
        self.assertIn("hash-based STARK/FRI only", ARCHITECTURE)


class TestMigrationTargetNamed(unittest.TestCase):
    def test_bip360_p2mr_then_shrincs(self):
        self.assertIn("BIP-360 P2MR", SPEC)
        self.assertIn("SHRINCS", SPEC)
        self.assertIn("no activation timeline", SPEC)

    def test_roadmap_phase1_item_matches_the_correction(self):
        self.assertIn("hash-based STARK proof-verification research",
                      ROADMAP)
        self.assertIn("BIP-360 P2MR container, then a SHRINCS", ROADMAP)


class TestNoKeyHidingOverclaim(unittest.TestCase):
    def test_spec_section5_does_not_claim_keys_are_hidden(self):
        # A Taproot vault's aggregate key is public from lock time;
        # section 5 must not resurrect the struck hiding claim.
        self.assertNotIn("No public key is ever exposed", SPEC)
        self.assertIn("Blast-radius control", SPEC)


if __name__ == "__main__":
    unittest.main()
