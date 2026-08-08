import unittest

from recording_ledger import Annotation, EnvironmentFingerprint, FrameReference, InputEvent, LedgerEvent, RecordingLedger


class RecordingLedgerTest(unittest.TestCase):
    def setUp(self):
        self.environment = EnvironmentFingerprint("macOS 15.6", "com.example.Editor", "1.0", {"width": 1440, "height": 900})
        self.ledger = RecordingLedger.create(self.environment, recording_id="rec-1")

    def test_records_local_frame_input_annotation_and_round_trips(self):
        self.ledger.add_frame(FrameReference("frame-1", "t0", "frames/0001.png", "macos-global-top-left", "com.example.Editor", 7))
        self.ledger.add_input(InputEvent("input-1", "t1", "mouse", {"button": "left", "x": 10, "y": 20}, "frame-1"))
        self.ledger.add_annotation(Annotation("note-1", "t2", "Save the document", "frame-1", "input-1"))
        restored = RecordingLedger.from_jsonl(self.ledger.to_jsonl())
        self.assertEqual(restored.recording_id, "rec-1")
        self.assertEqual(restored.environment, self.environment)
        self.assertEqual(restored.events, self.ledger.events)
        self.assertEqual([event.sequence for event in restored.events], [0, 1, 2])

    def test_key_input_rejects_typed_text(self):
        with self.assertRaisesRegex(ValueError, "typed text"):
            InputEvent("input-1", "t1", "key", {"text": "secret"})
        self.assertEqual(InputEvent("input-2", "t2", "key", {"key": "return"}).kind, "key")

    def test_references_must_exist_and_sequence_cannot_gap(self):
        with self.assertRaisesRegex(ValueError, "unknown frame"):
            self.ledger.add_annotation(Annotation("note-1", "t0", "bad ref", frame_id="missing"))
        with self.assertRaisesRegex(ValueError, "contiguously"):
            RecordingLedger("rec-1", self.environment, [LedgerEvent(1, "frame", {})])


if __name__ == "__main__":
    unittest.main()
