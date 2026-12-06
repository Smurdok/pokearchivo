import tempfile
import unittest
from pathlib import Path

from backend.domain.imports import Mode, Page, Side, PairStatus, propose_pairs
from backend.persistence.import_registry import ImportRegistry, DuplicateSource


class PairingTests(unittest.TestCase):
    def test_alternating_keeps_original_positions(self):
        pages = [Page(i, side) for i, side in enumerate(
            [Side.FRONT, Side.BACK, Side.FRONT, Side.BACK], 1)]
        pairs = propose_pairs(pages, Mode.ALTERNATING)
        self.assertEqual([(p.front, p.back) for p in pairs], [(1, 2), (3, 4)])
        self.assertTrue(all(p.status == PairStatus.READY for p in pairs))

    def test_fronts_only_no_back_required(self):
        pairs = propose_pairs([Page(1, Side.FRONT), Page(2, Side.UNKNOWN)], Mode.FRONT_ONLY)
        self.assertEqual([(p.front, p.back) for p in pairs], [(1, None), (2, None)])
        self.assertEqual([p.status for p in pairs], [PairStatus.READY, PairStatus.UNVERIFIED])

    def test_anomaly_does_not_shift_or_auto_confirm_later_pairs(self):
        pages = [Page(i, side) for i, side in enumerate(
            [Side.FRONT, Side.BLANK, Side.FRONT, Side.BACK, Side.FRONT], 1)]
        pairs = propose_pairs(pages, Mode.ALTERNATING)
        self.assertEqual([(p.front, p.back) for p in pairs], [(1, 2), (3, 4), (5, None)])
        self.assertTrue(all(p.status == PairStatus.REVIEW for p in pairs))

    def test_invalid_order_is_rejected(self):
        with self.assertRaises(ValueError):
            propose_pairs([Page(2), Page(1)], Mode.FRONT_ONLY)

    def test_unknown_sides_require_validation(self):
        pairs = propose_pairs([Page(1), Page(2)], Mode.ALTERNATING)
        self.assertEqual(pairs[0].status, PairStatus.UNVERIFIED)


class RegistryTests(unittest.TestCase):
    def test_duplicate_detection_survives_restart_and_is_collection_local(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "test.pdf"
            source.write_bytes(b"%PDF-1.4\nsynthetic fingerprint test")
            registry = ImportRegistry(root / "collection-a")
            first = registry.register(source, Mode.ALTERNATING)
            renamed = root / "renamed.pdf"
            renamed.write_bytes(source.read_bytes())
            with self.assertRaises(DuplicateSource) as error:
                ImportRegistry(root / "collection-a").register(renamed, Mode.FRONT_ONLY)
            self.assertEqual(error.exception.existing.id, first.id)
            self.assertNotEqual(
                ImportRegistry(root / "collection-b").register(source, Mode.FRONT_ONLY).id,
                first.id,
            )
            second = registry.register(source, Mode.ALTERNATING, allow_repeat=True)
            self.assertNotEqual(second.id, first.id)
            self.assertTrue(source.exists())
            self.assertEqual(source.read_bytes(), renamed.read_bytes())
            self.assertFalse((root / "collection-a" / "test.pdf").exists())


if __name__ == "__main__":
    unittest.main()
