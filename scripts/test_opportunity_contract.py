#!/usr/bin/env python3
from __future__ import annotations

import copy
import json
import tempfile
from pathlib import Path

from loop_short_story.evidence import validate_role_report
from loop_short_story.model import CLAIM_CONTRACT_VERSION, SCHEMA_VERSION
from loop_short_story.storage import content_hash
from self_test import make_claim, make_report, sample_draft


def _project(root: Path) -> Path:
    project = root / "project"
    (project / "drafts").mkdir(parents=True)
    (project / "drafts" / "v0.md").write_text(sample_draft(), encoding="utf-8")
    return project


def _report_with_opportunity(project: Path) -> dict:
    report, _ = make_report(project, "content", "prose", 1)
    report["scores"]["prose_naturalness"] = 4
    support = next(claim for claim in report["claims"] if claim["dimension"] == "prose_naturalness")
    opportunity = make_claim(
        "OP-CONTRACT-1",
        "prose_naturalness",
        None,
        "prose",
        support["location"]["paragraph"],
        support["location"]["sentence"],
        support["exact_quote"],
    )
    opportunity.update({
        "verdict": "opportunity",
        "severity": "minor",
        "diagnosis": "当前完整句意思清楚，但连续使用两个同义动作会产生轻微停顿",
        "counterexample": "若保留两个同义动作，读者仍能理解，但朗读节奏不会达到五分",
        "minimal_action": "删除该完整句中的第二个同义动作，保留事实、数字与选择顺序",
        "confidence": "high",
        "safe_to_attempt": True,
        "regression_risk": "low",
        "gap_to_five": "该完整句的两个同义动作造成一处可定位的轻微节奏停顿",
        "expected_gain": 1,
    })
    report["claims"].append(opportunity)
    return report


def _validate(project: Path, report: dict) -> dict:
    draft = project / "drafts" / "v0.md"
    assert report["draft_fingerprint"] == content_hash(draft)
    return validate_role_report(report, "content", "prose", "drafts/v0.md", draft)


def _assert_rejected(project: Path, report: dict, expected_fragment: str) -> None:
    outcome = _validate(project, report)
    assert not outcome["ok"], outcome
    assert any(expected_fragment in error for error in outcome["errors"]), outcome


def run() -> None:
    with tempfile.TemporaryDirectory(prefix="loop-short-story-opportunity-contract-") as temporary:
        project = _project(Path(temporary))
        compliant = _report_with_opportunity(project)
        assert compliant["schema_version"] == SCHEMA_VERSION
        assert compliant["claim_contract_version"] == CLAIM_CONTRACT_VERSION
        assert _validate(project, compliant)["ok"], _validate(project, compliant)

        for no_op in (
            "无需修改，保持当前完整句不变即可",
            "Keep this sentence unchanged; no revision is needed.",
        ):
            report = copy.deepcopy(compliant)
            report["claims"][-1]["minimal_action"] = no_op
            _assert_rejected(project, report, "no-op")

        supports_defect = copy.deepcopy(compliant)
        support = supports_defect["claims"][0]
        support["diagnosis"] = "当前句存在明确的指代歧义，首次阅读时需要回读才能确认人物"
        support["minimal_action"] = "将该句中的代词替换为人物全名，以消除首次阅读歧义"
        _assert_rejected(project, supports_defect, "verdict is supports")

        supports_rewrite = copy.deepcopy(compliant)
        supports_rewrite["claims"][0]["minimal_action"] = "压缩该完整句并删除第二个动作，以改善朗读节奏"
        _assert_rejected(project, supports_rewrite, "requests a substantive revision")

        low_confidence_safe = copy.deepcopy(compliant)
        low_confidence_safe["claims"][-1]["confidence"] = "low"
        _assert_rejected(project, low_confidence_safe, "must exactly reflect")

        medium_risk_safe = copy.deepcopy(compliant)
        medium_risk_safe["claims"][-1]["regression_risk"] = "medium"
        _assert_rejected(project, medium_risk_safe, "must exactly reflect")

        wrong_gain = copy.deepcopy(compliant)
        wrong_gain["claims"][-1]["expected_gain"] = 2
        _assert_rejected(project, wrong_gain, "must equal 1")

        unbound_action = copy.deepcopy(compliant)
        unbound_action["claims"][-1]["minimal_action"] = "删除后文另一个重复动作，以改善全文节奏"
        _assert_rejected(project, unbound_action, "bind its revision")

        old_contract = copy.deepcopy(compliant)
        old_contract.pop("claim_contract_version")
        _assert_rejected(project, old_contract, "must contain exactly")

    print(json.dumps({
        "ok": True,
        "opportunity_contract": "passed",
        "schema_version": SCHEMA_VERSION,
        "claim_contract_version": CLAIM_CONTRACT_VERSION,
    }, ensure_ascii=False))


if __name__ == "__main__":
    run()
