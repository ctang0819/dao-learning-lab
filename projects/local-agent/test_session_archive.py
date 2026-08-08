import tempfile
import unittest
from pathlib import Path

from agent_contract import AppendOnlyTrace, Session
from session_archive import SessionArchive


class SessionArchiveTest(unittest.TestCase):
    def test_persists_and_recovers_trace_without_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            session = Session.create("demo", session_id="sess-1")
            trace = AppendOnlyTrace()
            trace.record("action.rejected", session.session_id, {"reason": "confirmation required"}, timestamp="t0")
            archive = SessionArchive(directory)
            path = archive.save(session, trace)
            self.assertTrue(path.exists())
            self.assertEqual(archive.load_trace(session.session_id).events, trace.events)
            self.assertEqual(archive.load_session(session.session_id), session)
            self.assertEqual(Path(path).suffix, ".jsonl")


if __name__ == "__main__":
    unittest.main()
