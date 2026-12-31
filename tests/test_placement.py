import unittest

from namo.context import message, transcript
from namo.grading import CASES
from namo.placement import METHODS, TASK, fixtures, measure, numeric, packet
from namo.replay import RECORDING
from namo.storage import read


class PlacementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace = read(RECORDING)["a"]

    def test_only_the_sample_moves(self):
        *before, test = self.trace["events"]
        original = test["text"].splitlines()
        self.assertEqual((test["role"], len(original)), ("test", 49))
        rows = fixtures(self.trace)
        samples = set()
        for request, _ in CASES.values():
            position, _, needle = next(rows)
            self.assertEqual((position, needle), ("chat", request))
            variants = set()
            for i in range(50):
                position, events, sample = next(rows)
                self.assertEqual(position, i)
                self.assertEqual(events[:-2], before)
                self.assertEqual(events[-1], message("user", TASK))
                lines = events[-2]["text"].splitlines()
                self.assertEqual(lines.pop(i), sample)
                self.assertEqual(lines, original)
                variants.add((sample, len(transcript(events).encode())))
            self.assertEqual(len(variants), 1)
            samples.add(sample)
        self.assertEqual(len(samples), 7)  # Six cases share the default CSV.
        self.assertIsNone(next(rows, None))

    def test_bundled_recording_at_four_kib(self):
        expected = {
            "users":      (12,   0, False),
            "tail":       ( 0, 445, True),
            "edges":      (12, 396, True),
            "structured": (12,  12, False),
            "fold":       (12, 600, False),
            "full":       (12, 600, True),
        }
        for method in METHODS:
            kept, distinct = measure(self.trace, 4096, method)
            hits = sum(kept[i] for i in range(50))
            self.assertEqual((kept["chat"], hits, distinct), expected[method], method)

    def test_fold_erases_the_only_difference_even_with_room_to_spare(self):
        left, right = numeric(7), numeric(9)
        self.assertEqual(transcript(left).replace("7 rows", "9 rows"), transcript(right))
        self.assertNotEqual(packet(left, 4096, "tail"), packet(right, 4096, "tail"))
        self.assertEqual(packet(left, 4096, "fold"), packet(right, 4096, "fold"))

    def test_edges_and_fold_respect_utf8_at_tiny_budgets(self):
        events = [message("test", "茶🌿" * 20)]
        for method in ("edges", "fold"):
            for budget in range(1, 160):
                note = packet(events, budget, method)
                self.assertLessEqual(len(note.encode()), budget)
                self.assertNotIn("�", note)
            self.assertEqual(packet(events, 200, method), transcript(events))
