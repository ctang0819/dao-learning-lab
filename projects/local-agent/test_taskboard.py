import json
import subprocess
import sys
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
BOARD = HERE / "taskboard.json"


class TaskboardSmokeTest(unittest.TestCase):
    def test_board_schema_and_stage_order(self):
        board = json.loads(BOARD.read_text(encoding="utf-8"))
        self.assertEqual(board["schema_version"], 1)
        self.assertEqual([s["id"] for s in board["stages"]], ["stage-01", "stage-02", "stage-03", "stage-04", "stage-05"])
        for stage in board["stages"]:
            self.assertIn(stage["status"], {"planned", "in_progress", "blocked", "completed"})
            for task in stage["tasks"]:
                self.assertIn(task["status"], {"todo", "in_progress", "blocked", "done", "cancelled"})

    def test_list_command_renders_all_stages(self):
        result = subprocess.run([sys.executable, "taskboard.py", "list"], cwd=HERE, text=True, capture_output=True, check=True)
        self.assertIn("stage-01", result.stdout)
        self.assertIn("stage-05", result.stdout)
        self.assertIn("task-schema", result.stdout)


if __name__ == "__main__":
    unittest.main()
