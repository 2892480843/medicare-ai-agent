"""P5 tests — graph edge build + multi-hop referral BFS (pure).

The Postgres recursive-CTE path is verified separately against docker PG; the
in-memory BFS here is the same algorithm and the JSON-backend fallback.
"""
import unittest

from app.services.regulation.graph import build_edges, referral_chains_memory


def _claim(cid, org, doc, drug="阿莫西林"):
    return {"claim_id": cid, "org_id": org, "doctor_id": doc, "drug_name": drug}


class TestBuildEdges(unittest.TestCase):
    def test_shared_doctor_links_orgs(self):
        # D1 practices at A and B → A↔B shared_doctor edge
        edges = build_edges([_claim("c1", "A", "D1"), _claim("c2", "B", "D1")])
        pairs = {(e["src_id"], e["dst_id"]) for e in edges if e["rel"] == "shared_doctor"}
        self.assertIn(("A", "B"), pairs)
        self.assertIn(("B", "A"), pairs)  # both directions
        self.assertTrue(any(e["rel"] == "works_at" for e in edges))
        self.assertTrue(any(e["rel"] == "prescribes" for e in edges))

    def test_no_edge_without_shared_doctor(self):
        edges = build_edges([_claim("c1", "A", "D1"), _claim("c2", "B", "D2")])
        self.assertFalse(any(e["rel"] == "shared_doctor" for e in edges))


class TestReferralChains(unittest.TestCase):
    def _chain_claims(self):
        # A —D1— B —D2— C  (A and C share no doctor)
        return [
            _claim("c1", "A", "D1"), _claim("c2", "B", "D1"),
            _claim("c3", "B", "D2"), _claim("c4", "C", "D2"),
        ]

    def test_multi_hop_reachability(self):
        edges = build_edges(self._chain_claims())
        reach = {r["org"]: r["hops"] for r in referral_chains_memory(edges, "A", max_hops=3)}
        self.assertEqual(reach.get("B"), 1)
        self.assertEqual(reach.get("C"), 2)  # A→B→C

    def test_hop_limit_excludes_far_orgs(self):
        edges = build_edges(self._chain_claims())
        reach = {r["org"] for r in referral_chains_memory(edges, "A", max_hops=1)}
        self.assertIn("B", reach)
        self.assertNotIn("C", reach)  # C is 2 hops away

    def test_path_is_recorded(self):
        edges = build_edges(self._chain_claims())
        chains = referral_chains_memory(edges, "A", max_hops=3)
        c = next(r for r in chains if r["org"] == "C")
        self.assertEqual(c["path"], ["A", "B", "C"])


if __name__ == "__main__":
    unittest.main()
