"""Validate the talking-head golden artifact samples."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))





class TestGoldenScenarioArtifacts:
    """Validate golden scenario artifact samples against schemas."""

    GOLDEN_PATH = PROJECT_ROOT / "eval" / "golden_scenarios" / "talking_head_basic.json"

    @pytest.fixture
    def golden(self):
        if not self.GOLDEN_PATH.exists():
            pytest.skip("Golden scenario file not found")
        return json.loads(self.GOLDEN_PATH.read_text())

    def test_golden_file_structure(self, golden):
        assert "inputs" in golden
        assert "expected_artifacts" in golden
