"""
AgentCore — Test Suite
Tests for Ledger, Oracle, and Conference Room logic.
Uses mocked GCP/GitLab clients so no real credentials needed in CI.
"""

import pytest
import json
import sys
import os
from unittest.mock import MagicMock, patch, AsyncMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools', 'ledger'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools', 'oracle'))


# ── LEDGER TESTS ─────────────────────────────────────────────────────────────

class TestLedger:

    @patch("ledger._db")
    @patch("ledger._gl")
    def test_session_start_creates_document(self, mock_gl, mock_db):
        """session_start should write to Firestore and return a session_id."""
        mock_doc = MagicMock()
        mock_db.return_value.collection.return_value.document.return_value = mock_doc

        import ledger
        session_id = ledger.session_start(
            sprint_plan={"total_tasks": 5, "tasks": []},
            issue_iid=42,
            project_id=123,
        )

        assert session_id.startswith("session-123-42-")
        mock_doc.set.assert_called_once()

    @patch("ledger._db")
    @patch("ledger._gl")
    def test_checkpoint_before_saves_file_state(self, mock_gl, mock_db):
        """checkpoint_before should read current file content and store it."""
        mock_file = MagicMock()
        mock_file.decode.return_value = b"def hello(): pass"
        mock_file.blob_id = "abc123"
        mock_gl.return_value.projects.get.return_value.files.get.return_value = mock_file

        mock_col = MagicMock()
        mock_db.return_value.collection.return_value.document.return_value.collection.return_value.document.return_value = mock_col

        import ledger
        cp_id = ledger.checkpoint_before(
            session_id="session-123-42-20250101",
            agent_id="coder",
            action_type="file_edit",
            files=["src/auth.py"],
            project_id=123,
            description="Add JWT logic",
        )

        assert cp_id.startswith("cp-")
        mock_col.set.assert_called_once()
        call_data = mock_col.set.call_args[0][0]
        assert call_data["before_state"]["src/auth.py"]["content"] == "def hello(): pass"

    @patch("ledger._db")
    @patch("ledger._gl")
    def test_revert_restores_file_content(self, mock_gl, mock_db):
        """revert_to_checkpoint should call GitLab API to restore files."""
        before_state = {
            "src/auth.py": {
                "content": "# original content",
                "encoding": "utf-8",
                "blob_id": "orig123",
            }
        }
        mock_db.return_value.collection.return_value.document.return_value\
            .collection.return_value.document.return_value.get.return_value\
            .to_dict.return_value = {
                "files": ["src/auth.py"],
                "before_state": before_state,
            }

        mock_project = MagicMock()
        mock_gl.return_value.projects.get.return_value = mock_project

        import ledger
        result = ledger.revert_to_checkpoint(
            session_id="session-123-42",
            checkpoint_id="cp-001",
            project_id=123,
            branch="feature/test",
            reason="test revert",
        )

        assert result["success"] is True
        assert len(result["reverted_files"]) == 1
        mock_project.files.update.assert_called_once()

    @patch("ledger._db")
    @patch("ledger._gl")
    def test_revert_deletes_new_files(self, mock_gl, mock_db):
        """revert should delete files that didn't exist before the checkpoint."""
        mock_db.return_value.collection.return_value.document.return_value\
            .collection.return_value.document.return_value.get.return_value\
            .to_dict.return_value = {
                "files": ["src/new_file.py"],
                "before_state": {"src/new_file.py": None},  # None = didn't exist
            }

        mock_project = MagicMock()
        mock_gl.return_value.projects.get.return_value = mock_project

        import ledger
        result = ledger.revert_to_checkpoint(
            session_id="session-123-42",
            checkpoint_id="cp-002",
            project_id=123,
            branch="feature/test",
        )

        assert result["reverted_files"][0]["action"] == "deleted"
        mock_project.files.delete.assert_called_once()

    def test_tool_dispatch_unknown_returns_error(self):
        import ledger
        result = ledger.handle_tool_call("nonexistent_tool", {})
        assert "error" in result

    @patch("ledger._db")
    @patch("ledger._gl")
    def test_get_checkpoint_diff(self, mock_gl, mock_db):
        """get_checkpoint_diff should return before/after diff."""
        mock_db.return_value.collection.return_value.document.return_value\
            .collection.return_value.document.return_value.get.return_value\
            .to_dict.return_value = {
                "before_state": {"src/auth.py": {"content": "before"}},
                "after_state":  {"src/auth.py": {"content": "after"}},
            }

        import ledger
        diff = ledger.get_checkpoint_diff("session-1", "cp-1")
        assert diff["diffs"]["src/auth.py"]["before"] == "before"
        assert diff["diffs"]["src/auth.py"]["after"] == "after"
        assert diff["diffs"]["src/auth.py"]["action"] == "modified"


# ── ORACLE TESTS ─────────────────────────────────────────────────────────────

class TestOracle:

    def test_regex_fallback_parse_python(self):
        """_regex_fallback_parse should extract Python functions."""
        import oracle
        content = """
import os
import sys

def authenticate(user_id: str, token: str) -> bool:
    '''Validates a user token.'''
    return True

def logout(session_id: str) -> None:
    pass
"""
        result = oracle._regex_fallback_parse(content, "python")
        fn_names = [f["name"] for f in result["functions"]]
        assert "authenticate" in fn_names
        assert "logout" in fn_names
        assert len(result["imports"]) == 2

    def test_regex_fallback_parse_typescript(self):
        """_regex_fallback_parse should handle TypeScript."""
        import oracle
        content = """
import { Request, Response } from 'express'
import jwt from 'jsonwebtoken'

async function validateToken(req: Request): Promise<boolean> {
    return true
}
"""
        result = oracle._regex_fallback_parse(content, "typescript")
        assert len(result["imports"]) >= 1

    def test_cosine_similarity(self):
        """Cosine similarity between identical vectors should be 1.0."""
        import oracle
        vec = [1.0, 0.5, 0.3, 0.8]
        sim = oracle._cosine_sim(vec, vec)
        assert abs(sim - 1.0) < 1e-6

    def test_cosine_similarity_orthogonal(self):
        """Orthogonal vectors should have similarity 0."""
        import oracle
        a = [1.0, 0.0]
        b = [0.0, 1.0]
        sim = oracle._cosine_sim(a, b)
        assert abs(sim) < 1e-6

    def test_doc_id_stable(self):
        """Same inputs should always produce the same doc ID."""
        import oracle
        id1 = oracle._doc_id(123, "src/auth.py")
        id2 = oracle._doc_id(123, "src/auth.py")
        assert id1 == id2

    def test_doc_id_different_projects(self):
        """Different project IDs should produce different doc IDs."""
        import oracle
        id1 = oracle._doc_id(123, "src/auth.py")
        id2 = oracle._doc_id(456, "src/auth.py")
        assert id1 != id2

    @patch("oracle._db")
    @patch("oracle._embed_client")
    def test_oracle_search_returns_above_threshold(self, mock_embed, mock_db):
        """oracle_search should filter out results below SIMILARITY_THRESHOLD."""
        import oracle

        # Mock embedding client
        mock_embed.return_value.get_embeddings.return_value = [
            MagicMock(values=[1.0, 0.0, 0.0])
        ]

        # Mock Firestore to raise (forces fallback path)
        mock_db.return_value.collection.return_value.where.return_value\
            .find_nearest.side_effect = Exception("vector search unavailable")

        # Mock fallback docs — one above threshold, one below
        high_sim_doc = MagicMock()
        high_sim_doc.to_dict.return_value = {
            "name": "validateToken",
            "file_path": "src/auth.ts",
            "embedding": [1.0, 0.0, 0.0],  # cosine sim = 1.0
        }
        low_sim_doc = MagicMock()
        low_sim_doc.to_dict.return_value = {
            "name": "renderPage",
            "file_path": "src/ui.tsx",
            "embedding": [0.0, 1.0, 0.0],  # cosine sim = 0.0
        }
        mock_db.return_value.collection.return_value.where.return_value\
            .stream.return_value = [high_sim_doc, low_sim_doc]

        results = oracle.oracle_search(project_id=123, query="validate authentication token")
        assert len(results) == 1
        assert results[0]["name"] == "validateToken"

    def test_tool_dispatch_unknown_returns_error(self):
        import oracle
        result = oracle.handle_tool_call("nonexistent_tool", {})
        assert "error" in result


# ── CONFERENCE ROOM TESTS ─────────────────────────────────────────────────────

class TestConferenceRoom:

    def test_verdict_blocked_on_critical_bug(self):
        """Manager should return blocked if any critical bug exists."""
        # Simple verdict logic test — no mocks needed
        bug_report = {
            "bugs": [{"severity": "critical", "file": "auth.py", "line": 42, "description": "missing import"}],
            "verdict": "block",
        }
        reviewer_report = {"verdict": "request_changes", "findings": []}

        verdict = _compute_verdict(bug_report, reviewer_report)
        assert verdict == "blocked"

    def test_verdict_amber_on_high_bug(self):
        bug_report = {
            "bugs": [{"severity": "high", "file": "auth.py", "line": 10, "description": "weak token"}],
            "verdict": "proceed_with_fixes",
        }
        reviewer_report = {"verdict": "request_changes", "findings": []}
        verdict = _compute_verdict(bug_report, reviewer_report)
        assert verdict == "amber"

    def test_verdict_green_on_low_bugs(self):
        bug_report = {
            "bugs": [{"severity": "low", "file": "auth.py", "line": 5, "description": "typo"}],
            "verdict": "proceed",
        }
        reviewer_report = {"verdict": "approve", "findings": []}
        verdict = _compute_verdict(bug_report, reviewer_report)
        assert verdict == "green"


def _compute_verdict(bug_report: dict, reviewer_report: dict) -> str:
    """Reproduce Manager Agent verdict logic for testing."""
    bugs     = bug_report.get("bugs", [])
    severities = {b["severity"] for b in bugs}
    reviewer_v = reviewer_report.get("verdict", "approve")

    if "critical" in severities or reviewer_v == "block":
        return "blocked"
    if "high" in severities or reviewer_v == "request_changes":
        return "amber"
    return "green"
