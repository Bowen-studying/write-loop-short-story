#!/usr/bin/env python3
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from jsonschema import Draft202012Validator

from loop_short_story.agent_dx import (
    artifact_schema,
    next_machine,
    prepare_exceptions,
    prepare_review,
    prepare_revision,
    scaffold_architecture,
)
from loop_short_story.evidence import validate_role_report
from loop_short_story.model import ProjectError, REFERENCE_CLAIM_CONTRACT_VERSION, SCHEMA_VERSION
from loop_short_story.schemas import validate_architecture, validate_draft, validate_spec
from loop_short_story.storage import (
    append_event,
    content_hash,
    draft_sentence,
    exact_duplicate_ratio,
    file_hash,
    load_state,
    project_path,
    read_json,
    replay_ledger,
    value_hash,
    write_json,
)
from loop_short_story.workflow import (
    decide,
    init_project,
    record_content_review,
    record_copyedit_review,
    record_draft,
    validate_project,
)
from self_test import make_claim, make_report, write_literary_bundle, write_review_bundle
from test_quality_routing import bootstrap


REPO_ROOT = Path(__file__).resolve().parent.parent
CLI_PATH = Path(__file__).resolve().parent / "loop_project.py"


def _cli(*args: str) -> dict:
    completed = subprocess.run(
        [sys.executable, str(CLI_PATH), *args],
        cwd=REPO_ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    output = json.loads(completed.stdout)
    assert completed.returncode == 0, output
    assert output["ok"], output
    return output


def _citation_lookup(index: dict) -> dict[tuple[int, int], str]:
    return {
        (value["paragraph"], value["sentence"]): identifier
        for identifier, value in index["sentences"].items()
    }


def _as_reference_report(project: Path, legacy: dict) -> dict:
    draft = project / legacy["draft"]
    index_path = draft.with_suffix(".text.json")
    index = read_json(index_path)
    lookup = _citation_lookup(index)
    report = copy.deepcopy(legacy)
    report["claim_contract_version"] = REFERENCE_CLAIM_CONTRACT_VERSION
    report["text_index"] = str(index_path.relative_to(project)).replace("\\", "/")
    report["text_index_fingerprint"] = value_hash(index)
    report["coverage"] = {
        "paragraph_ids": [item["id"] for item in index["paragraphs"]],
        "sentence_count": len(index["sentences"]),
    }
    report["coverage_anchor_ids"] = [
        lookup[(item["paragraph"], item["sentence"])]
        for item in report.pop("coverage_anchors")
    ]
    for claim in report["claims"]:
        claim["citation_id"] = lookup[(claim["location"]["paragraph"], claim["location"]["sentence"])]
        claim.pop("location")
        claim.pop("exact_quote")
    return report


def _reference_report(project: Path, role: str) -> dict:
    legacy, _ = make_report(project, "content", role, 71)
    return _as_reference_report(project, legacy)


def _reference_phase_report(project: Path, phase: str, role: str, run: int) -> dict:
    legacy, _ = make_report(project, phase, role, run)
    return _as_reference_report(project, legacy)


def run() -> None:
    story_schema = artifact_schema("story-spec")
    assert story_schema["$schema"].endswith("2020-12/schema")
    assert "/v3/" in story_schema["$id"]
    assert story_schema["additionalProperties"] is False
    assert story_schema["properties"]["extensions"]["additionalProperties"] is True
    assert "extensions" not in story_schema["properties"]["premise"]["properties"]
    review_schema = artifact_schema("content-review")
    assert len(review_schema["oneOf"]) == 4
    for artifact in (
        "story-spec", "architecture", "draft", "content-review", "copyedit-review",
        "literary-gates", "cold-reader", "cold-reader-input", "adjudication",
        "revision-impact", "copyedit-exceptions", "next-machine", "text-index",
    ):
        Draft202012Validator.check_schema(artifact_schema(artifact))

    with tempfile.TemporaryDirectory(prefix="loop-dx-") as temporary:
        root = Path(temporary) / "中文 交接"
        root.mkdir()
        project = bootstrap(root, "故事 一")
        state = load_state(project)
        draft = project / state["current_draft"]
        index_path = draft.with_suffix(".text.json")
        index = read_json(index_path)
        assert index["draft_fingerprint"] == content_hash(draft)
        assert len(index["sentences"]) > 0

        public_handoff = root / "公开 CLI 架构交接"
        _cli("init", str(public_handoff), "--execution-mode", "multi_agent", "--entry-mode", "existing_material")
        write_json(public_handoff / "story_spec.json", read_json(project / "story_spec.json"))
        _cli("approve", "spec", str(public_handoff))
        spec_machine = _cli("next", str(public_handoff), "--machine")["machine"]
        assert spec_machine["stage"] == "spec_approved"
        scaffold_command = spec_machine["scaffold"]
        assert scaffold_command["argv"][2:5] == ["scaffold", "architecture", str(public_handoff)]
        assert Path(scaffold_command["output"]["absolute_path"]) == (public_handoff / "architecture.json").resolve()
        scaffold_run = subprocess.run(
            scaffold_command["argv"], cwd=REPO_ROOT, text=True, encoding="utf-8", capture_output=True, check=False
        )
        assert scaffold_run.returncode == 0, scaffold_run.stdout
        assert (public_handoff / "architecture.json").is_file()
        write_json(public_handoff / "architecture.json", read_json(project / "architecture.json"))
        _cli("approve", "architecture", str(public_handoff))
        architecture_machine = _cli("next", str(public_handoff), "--machine")["machine"]
        assert architecture_machine["stage"] == "architecture_approved"
        assert architecture_machine["schema"]["artifact"] == "draft"
        draft_schema = _cli("schema", "draft")["schema"]
        assert draft_schema["$id"] == architecture_machine["schema"]["$id"]
        assert architecture_machine["record_draft"]["argv"][2:4] == ["record-draft", str(public_handoff)]

        machine = next_machine(str(project))["machine"]
        assert machine["stage"] == "content_reviewing"
        assert machine["role"] == ["causality", "conversion", "character", "prose"]
        assert machine["forbidden_provenance"]["instance_ids"]
        assert machine["schema"]["artifact"] == "content-review"
        assert [item["role"] for item in machine["prepare_review_commands"]] == [
            "causality", "conversion", "character", "prose"
        ]
        for item in machine["prepare_review_commands"]:
            argv = item["prepare_review"]["argv"]
            assert argv[2:5] == ["prepare-review", "content", str(project)]
            assert argv[5] == item["role"]
            assert "<instance-id>" in argv and "<run-id>" in argv
            assert Path(item["output"]["absolute_path"]).is_absolute()
        assert machine["record_review"]["argv"][2:4] == ["record-review", "content"]
        assert [item["role"] for item in machine["aggregate_prepare_commands"]] == [
            "literary_auditor", "cold_reader_1", "cold_reader_2"
        ]
        literary_command = machine["aggregate_prepare_commands"][0]
        assert literary_command["schema"]["artifact"] == "literary-gates"
        assert "--bundle" in literary_command["prepare_review"]["argv"]
        assert all(Path(item["output"]["absolute_path"]).is_absolute() for item in machine["aggregate_prepare_commands"])
        public_content_bundle = Path(machine["record_review"]["directory"]["absolute_path"])
        public_content_bundle.mkdir(parents=True)
        for role in ("causality", "conversion", "character", "prose"):
            write_json(public_content_bundle / f"{role}.json", _reference_report(project, role))
        for sequence, item in enumerate(machine["aggregate_prepare_commands"], start=1):
            argv = [
                f"dx-aggregate-instance-{sequence}" if token == "<instance-id>" else
                f"dx-aggregate-run-{sequence}" if token == "<run-id>" else token
                for token in item["prepare_review"]["argv"]
            ]
            aggregate_run = subprocess.run(
                argv, cwd=REPO_ROOT, text=True, encoding="utf-8", capture_output=True, check=False
            )
            aggregate_output = json.loads(aggregate_run.stdout)
            assert aggregate_run.returncode == 0, aggregate_output
            assert aggregate_output["schema"]["$id"] == item["schema"]["$id"]
            assert Path(item["output"]["absolute_path"]).is_file()
        prepared_literary = read_json(public_content_bundle / "literary-gates.json")
        assert prepared_literary["claim_bindings"]
        assert prepared_literary["drift"]["checks"][0]["category"] == "number"
        prepared_cold = read_json(public_content_bundle / "cold-reader-1.json")
        assert prepared_cold["input_scope"] == ["draft"]
        cold_command = next(item for item in machine["aggregate_prepare_commands"] if item["role"] == "cold_reader_1")
        input_contract = cold_command["review_input"]["contract"]
        input_path = Path(cold_command["review_input"]["absolute_path"])
        assert input_path.is_file() and read_json(input_path) == input_contract
        assert prepared_cold["review_input"] == input_path.name
        assert prepared_cold["review_input_fingerprint"] == cold_command["review_input"]["fingerprint"]
        assert [item["id"] for item in input_contract["reserved_confusions"]] == ["CR1-01", "CR1-02", "CR1-03"]
        assert cold_command["review_input"]["schema"]["artifact"] == "cold-reader-input"
        windows_cli = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).parent / "loop_project.py"),
                "next",
                str(project),
                "--machine",
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        windows_cli_output = json.loads(windows_cli.stdout)
        assert windows_cli.returncode == 0 and windows_cli_output["stage"] == "content_reviewing"

        prepared_path = root / "Agent 输出 含空格.json"
        prepared = prepare_review(
            "content", str(project), "causality", "dx-agent-a", "dx-run-a", str(prepared_path)
        )
        assert prepared["ready_for_agent"] is True
        assert prepared["report"]["reviewer"]["instance_id"] == "dx-agent-a"
        assert prepared["report"]["coverage"]["paragraph_ids"]
        assert all("citation_id" in claim and "exact_quote" not in claim for claim in prepared["report"]["claims"])
        repeated_prepare = prepare_review(
            "content", str(project), "causality", "dx-agent-a", "dx-run-a", str(prepared_path)
        )
        assert repeated_prepare["idempotent"] is True

        report = _reference_report(project, "causality")
        Draft202012Validator(review_schema).validate(report)
        raw_before = copy.deepcopy(report)
        checked = validate_role_report(report, "content", "causality", state["current_draft"], draft)
        assert checked["ok"], checked
        assert report == raw_before, "citation expansion must not mutate raw Agent output"
        bad_citation = copy.deepcopy(report)
        bad_citation["claims"][0]["citation_id"] = "s-does-not-exist-01"
        rejected = validate_role_report(bad_citation, "content", "causality", state["current_draft"], draft)
        assert not rejected["ok"]
        assert rejected["diagnostics"][0]["json_pointer"] == "/claims/0/citation_id"
        assert all(
            set(item) == {"code", "json_pointer", "expected", "actual", "hint"}
            for item in rejected["diagnostics"]
        )
        bad_verdict = copy.deepcopy(report)
        bad_verdict["claims"][0]["verdict"] = "pass"
        verdict_rejected = validate_role_report(bad_verdict, "content", "causality", state["current_draft"], draft)
        assert any(item["json_pointer"] == "/claims/0/verdict" and item["code"] == "ENUM_INVALID" for item in verdict_rejected["diagnostics"])
        missing_diagnosis = copy.deepcopy(report)
        missing_diagnosis["claims"][0].pop("diagnosis")
        diagnosis_rejected = validate_role_report(missing_diagnosis, "content", "causality", state["current_draft"], draft)
        assert any(item["json_pointer"] == "/claims/0/diagnosis" and item["code"] == "REQUIRED_VALUE_MISSING" for item in diagnosis_rejected["diagnostics"])
        extra_claim = copy.deepcopy(report)
        extra_claim["claims"][0]["extensions"] = {"forbidden": True}
        extra_rejected = validate_role_report(extra_claim, "content", "causality", state["current_draft"], draft)
        assert any(item["json_pointer"] == "/claims/0/extensions" and item["code"] == "SCHEMA_SHAPE_INVALID" for item in extra_rejected["diagnostics"])

        _, before_events = replay_ledger(project)
        candidate = root / "故事 一-v0.md"
        duplicate = record_draft(str(project), str(candidate), "故事 一-author", "故事 一-author-run")
        _, after_events = replay_ledger(project)
        assert duplicate["idempotent"] is True
        assert len(before_events) == len(after_events)

        review_source = root / "审稿 bundle 含空格"
        write_review_bundle(project, review_source, "content")
        interrupted_destination = project / "reviews" / "content-r1-v0"
        interrupted_destination.mkdir()
        first_source_file = next(review_source.glob("*.json"))
        shutil.copyfile(first_source_file, interrupted_destination / first_source_file.name)
        first_import = record_content_review(str(project), str(review_source))
        assert first_import["ok"] and first_import["stage"] == "copyedit_reviewing", first_import
        assert (interrupted_destination / "manifest.json").is_file()
        assert all((interrupted_destination / path.name).is_file() for path in review_source.glob("*.json"))
        _, imported_events = replay_ledger(project)
        duplicate_import = record_content_review(str(project), str(review_source))
        _, repeated_import_events = replay_ledger(project)
        assert duplicate_import["idempotent"] is True
        assert len(imported_events) == len(repeated_import_events)

        mismatch_project = bootstrap(root, "中断冲突")
        mismatch_source = root / "中断冲突 bundle"
        write_review_bundle(mismatch_project, mismatch_source, "content")
        mismatch_destination = mismatch_project / "reviews" / "content-r1-v0"
        mismatch_destination.mkdir()
        mismatch_name = next(mismatch_source.glob("*.json")).name
        mismatched_bytes = (mismatch_source / mismatch_name).read_bytes() + b" "
        (mismatch_destination / mismatch_name).write_bytes(mismatched_bytes)
        try:
            record_content_review(str(mismatch_project), str(mismatch_source))
        except ProjectError as exc:
            assert "cannot be resumed safely" in str(exc)
        else:
            raise AssertionError("partial review import with conflicting bytes must fail closed")
        assert not (mismatch_destination / "manifest.json").exists()

        bom_project = bootstrap(root, "BOM review")
        bom_source = root / "BOM review bundle"
        write_review_bundle(bom_project, bom_source, "content")
        bom_report = bom_source / "cold-reader-1.json"
        bom_report.write_bytes(b"\xef\xbb\xbf" + bom_report.read_bytes())
        bom_import = record_content_review(str(bom_project), str(bom_source))
        assert bom_import["ok"], bom_import
        bom_manifest = read_json(bom_project / "reviews" / "content-r1-v0" / "manifest.json")
        bom_entry = next(item for item in bom_manifest["files"] if item["path"] == "cold-reader-1.json")
        assert bom_entry["sha256"] == file_hash(bom_report)
        generated_json = root / "generated.json"
        write_json(generated_json, {"ok": True})
        assert not generated_json.read_bytes().startswith(b"\xef\xbb\xbf")

        copyedit_next = next_machine(str(project))["machine"]
        assert copyedit_next["role"] == ["syntax", "coherence", "readaloud"]
        assert [item["role"] for item in copyedit_next["prepare_review_commands"]] == [
            "syntax", "coherence", "readaloud"
        ]
        assert copyedit_next["record_review"]["argv"][2:4] == ["record-review", "copyedit"]
        assert [item["role"] for item in copyedit_next["aggregate_prepare_commands"]] == ["adjudicator"]
        assert copyedit_next["aggregate_prepare_commands"][0]["schema"]["artifact"] == "adjudication"
        assert "--bundle" in copyedit_next["aggregate_prepare_commands"][0]["prepare_review"]["argv"]
        public_copyedit_bundle = Path(copyedit_next["record_review"]["directory"]["absolute_path"])
        public_copyedit_bundle.mkdir(parents=True)
        for run_number, role in enumerate(("syntax", "coherence", "readaloud"), start=1):
            write_json(
                public_copyedit_bundle / f"{role}.json",
                _reference_phase_report(project, "copyedit", role, run_number),
            )
        adjudicator_command = copyedit_next["aggregate_prepare_commands"][0]
        adjudicator_argv = [
            "dx-adjudicator-instance" if token == "<instance-id>" else
            "dx-adjudicator-run" if token == "<run-id>" else token
            for token in adjudicator_command["prepare_review"]["argv"]
        ]
        adjudicator_run = subprocess.run(
            adjudicator_argv, cwd=REPO_ROOT, text=True, encoding="utf-8", capture_output=True, check=False
        )
        adjudicator_output = json.loads(adjudicator_run.stdout)
        assert adjudicator_run.returncode == 0, adjudicator_output
        prepared_adjudication = read_json(public_copyedit_bundle / "adjudication.json")
        expected_copyedit_claims = sum(
            len(read_json(public_copyedit_bundle / f"{role}.json")["claims"])
            for role in ("syntax", "coherence", "readaloud")
        )
        assert len(prepared_adjudication["decisions"]) == expected_copyedit_claims
        copyedit = prepare_review(
            "copyedit", str(project), "syntax", "dx-agent-copy", "dx-run-copy"
        )
        assert copyedit["report"]["input_scope"] == ["draft", "copyedit.lock"]

        append_event(project, "test_human_fixture", {
            "stage": "human_decision_required", "pending_decision": {"kind": "content_tradeoff"},
        })
        human_next = next_machine(str(project))["machine"]
        assert human_next["allowed_next_actions"] == ["decide accept", "decide reject"]

        scaffold_path = root / "架构 scaffold.json"
        first_scaffold = scaffold_architecture(str(project), str(scaffold_path))
        second_scaffold = scaffold_architecture(str(project), str(scaffold_path))
        assert len(first_scaffold["scaffold"]["scenes"]) == 5
        assert len(first_scaffold["scaffold"]["loops"]) == 2
        Draft202012Validator(artifact_schema("architecture")).validate(first_scaffold["scaffold"])
        assert second_scaffold["idempotent"] is True

        spec = read_json(project / "story_spec.json")
        diagnostic_spec_path = root / "diagnostic story spec.json"
        nested_extra_spec = copy.deepcopy(spec)
        nested_extra_spec["premise"]["rogue"] = "forbidden"
        write_json(diagnostic_spec_path, nested_extra_spec)
        nested_extra = validate_spec(diagnostic_spec_path)
        assert nested_extra["diagnostics"][0]["json_pointer"] == "/premise/rogue"
        assert nested_extra["diagnostics"][0]["code"] == "SCHEMA_SHAPE_INVALID"
        missing_spec = copy.deepcopy(spec)
        missing_spec["premise"].pop("reader_promise")
        write_json(diagnostic_spec_path, missing_spec)
        missing_nested = validate_spec(diagnostic_spec_path)
        assert missing_nested["diagnostics"][0]["json_pointer"] == "/premise/reader_promise"
        assert missing_nested["diagnostics"][0]["code"] == "REQUIRED_VALUE_MISSING"
        invalid_extensions_spec = copy.deepcopy(spec)
        invalid_extensions_spec["extensions"] = "not-an-object"
        write_json(diagnostic_spec_path, invalid_extensions_spec)
        invalid_extensions = validate_spec(diagnostic_spec_path)
        assert any(
            item["json_pointer"] == "/extensions" and item["code"] == "SCHEMA_TYPE_INVALID"
            for item in invalid_extensions["diagnostics"]
        )

        unique_draft = root / "unique-normal.md"
        unique_draft.write_text(
            "# 正常样本\n\n" + "".join(
                f"第{index}次记录呈现不同事件和明确选择依据，结尾留下独立后果。"
                for index in range(1, 76)
            ),
            encoding="utf-8",
        )
        assert exact_duplicate_ratio(unique_draft.read_text(encoding="utf-8")) == 0.0
        assert validate_draft(unique_draft)["ok"], validate_draft(unique_draft)
        repeated_draft = root / "repeated.md"
        repeated_draft.write_text("# 重复样本\n\n" + "同一个完整句子被原样重复并稀释正文。" * 80, encoding="utf-8")
        assert exact_duplicate_ratio(repeated_draft.read_text(encoding="utf-8")) > 0.15
        assert not validate_draft(repeated_draft)["ok"]
        fragments_draft = root / "fragments.md"
        fragments_draft.write_text(
            "# 碎片样本\n\n" + "\n\n".join(chr(0x4E00 + index) for index in range(1200)),
            encoding="utf-8",
        )
        assert exact_duplicate_ratio(fragments_draft.read_text(encoding="utf-8")) == 1.0
        assert not validate_draft(fragments_draft)["ok"]

        diagnostic_architecture_path = root / "diagnostic architecture.json"
        bad_category_architecture = read_json(project / "architecture.json")
        bad_category_architecture["continuity"][0]["category"] = "invalid-category"
        write_json(diagnostic_architecture_path, bad_category_architecture)
        bad_category = validate_architecture(diagnostic_architecture_path, project / "story_spec.json")
        assert any(
            item["json_pointer"] == "/continuity/0/category" and item["code"] == "ENUM_INVALID"
            for item in bad_category["diagnostics"]
        )
        rogue_scene_architecture = read_json(project / "architecture.json")
        rogue_scene_architecture["scenes"][0]["rogue"] = "forbidden"
        write_json(diagnostic_architecture_path, rogue_scene_architecture)
        rogue_scene = validate_architecture(diagnostic_architecture_path, project / "story_spec.json")
        assert any(
            item["json_pointer"] == "/scenes/0/rogue" and item["code"] == "SCHEMA_SHAPE_INVALID"
            for item in rogue_scene["diagnostics"]
        )

        spec["extensions"] = {"host_trace": "allowed-only-here"}
        write_json(project / "story_spec.json", spec)
        assert validate_spec(project / "story_spec.json")["ok"]
        spec["unexpected_host_trace"] = "forbidden"
        write_json(project / "story_spec.json", spec)
        extra = validate_spec(project / "story_spec.json")
        assert not extra["ok"] and extra["diagnostics"]
        assert extra["diagnostics"][0]["code"] == "SCHEMA_SHAPE_INVALID"
        assert extra["diagnostics"][0]["json_pointer"] == "/unexpected_host_trace"
        assert extra["diagnostics"][0]["actual"] == "unexpected_host_trace"
        spec.pop("unexpected_host_trace")
        spec["schema_version"] = 2
        write_json(project / "story_spec.json", spec)
        historical = validate_spec(project / "story_spec.json")
        assert not historical["ok"]
        assert historical["diagnostics"][0]["code"] == "SCHEMA_VERSION_UNSUPPORTED"

        revision_project = bootstrap(root, "修订 接手")
        revision_state = load_state(revision_project)
        revision_report = _reference_report(revision_project, "causality")
        failing = revision_report["claims"][0]
        failing.update({
            "verdict": "fails",
            "severity": "major",
            "diagnosis": "该句没有交代行动依据，首次阅读无法确认先后因果。",
            "counterexample": "也可能是主角在得知证据之前就凭巧合采取了行动。",
            "minimal_action": "修改该句，补入主角当时已经掌握的证据和选择依据。",
            "confidence": "high",
            "safe_to_attempt": False,
            "regression_risk": "medium",
            "gap_to_five": None,
            "expected_gain": 0,
        })
        revision_review = revision_project / "reviews" / "dx-v3-revision"
        revision_review.mkdir()
        write_json(revision_review / "causality.json", revision_report)
        append_event(revision_project, "test_v3_revision_fixture", {
            "stage": "revision_required",
            "current_review": "reviews/dx-v3-revision",
            "next_revision_kind": "repair",
            "next_layer": "structure",
            "target_dimension": "causal_logic",
        })
        revision_machine = next_machine(str(revision_project))["machine"]
        assert revision_machine["next_revision_kind"] == "repair"
        assert revision_machine["next_layer"] == "structure"
        assert revision_machine["target_dimension"] == "causal_logic"
        assert revision_machine["source"]["path"] == revision_state["current_draft"]
        assert revision_machine["eligible_claim_ids"] == [failing["id"]]
        assert revision_machine["eligible_claims"][0]["citation_id"] == failing["citation_id"]
        evidence_quote = revision_machine["eligible_claims"][0]["evidence"]["exact_quote"]
        source_path = revision_project / revision_state["current_draft"]
        source_text = source_path.read_text(encoding="utf-8")
        candidate_path = root / "修订 候选全文.md"
        candidate_path.write_text(
            source_text.replace(evidence_quote, evidence_quote + "这项补证明确了行动发生前的已知信息。", 1),
            encoding="utf-8",
        )
        impact_path = root / "修订 impact.json"
        prepare_cli = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).parent / "loop_project.py"),
                "prepare-revision",
                str(revision_project),
                str(candidate_path),
                "--claim-id",
                failing["id"],
                "--output",
                str(impact_path),
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        prepared_revision = json.loads(prepare_cli.stdout)
        assert prepare_cli.returncode == 0, prepared_revision
        assert prepared_revision["impact"]["kind"] == "repair"
        assert prepared_revision["impact"]["source_fingerprint"] == content_hash(source_path)
        assert prepared_revision["impact"]["candidate_fingerprint"] == content_hash(candidate_path)
        assert prepared_revision["impact"]["protected_invariants"]["ending_meaning"] is True
        assert prepared_revision["impact"]["changes"][0]["before"] == evidence_quote
        recorded_revision = record_draft(
            str(revision_project), str(candidate_path), "revision-fresh-agent", "revision-fresh-run", str(impact_path)
        )
        assert recorded_revision["ok"], recorded_revision

        v3_project = bootstrap(root, "完整 v3 链路")
        v3_bundle = root / "完整 v3 content bundle"
        v3_bundle.mkdir()
        for run_number, role in enumerate(("causality", "conversion", "character", "prose"), start=1):
            legacy_report, _ = make_report(v3_project, "content", role, run_number)
            if role == "causality":
                draft_text = (v3_project / "drafts" / "v0.md").read_text(encoding="utf-8")
                for offset, (dimension, paragraph, sentence) in enumerate((
                    ("causal_logic", 26, 1),
                    ("information_progression", 38, 2),
                ), start=1):
                    quote = draft_sentence(draft_text, paragraph, sentence)
                    opportunity = make_claim(
                        f"content-causality-O{offset}", dimension, None, "structure",
                        paragraph, sentence, quote,
                    )
                    opportunity.update({
                        "verdict": "opportunity",
                        "severity": "minor",
                        "diagnosis": "当前因果已经成立，但该句仍可更明确呈现选择依据。",
                        "counterexample": "若读者忽略相邻信息，可能把行动理解成没有依据的巧合。",
                        "minimal_action": "修改该句，补入一处明确连接既有证据与当前行动的短语。",
                        "confidence": "high",
                        "safe_to_attempt": True,
                        "regression_risk": "low",
                        "gap_to_five": "当前证据链清楚但选择依据仍可减少一次推断。",
                        "expected_gain": 1,
                    })
                    legacy_report["claims"].append(opportunity)
                    legacy_report["scores"][dimension] = 4
            write_json(v3_bundle / f"{role}.json", legacy_report)
        write_literary_bundle(v3_project, v3_bundle, "full-v3")
        for role in ("causality", "conversion", "character", "prose"):
            legacy_report = read_json(v3_bundle / f"{role}.json")
            write_json(v3_bundle / f"{role}.json", _as_reference_report(v3_project, legacy_report))
        v3_reviewed = record_content_review(str(v3_project), str(v3_bundle))
        assert v3_reviewed["stage"] == "revision_required", v3_reviewed
        v3_machine = next_machine(str(v3_project))["machine"]
        assert v3_machine["eligible_claims"]
        assert all(item["citation_id"] for item in v3_machine["eligible_claims"])
        selected_claim = v3_machine["eligible_claims"][0]
        selected_quote = selected_claim["evidence"]["exact_quote"]
        v3_source = v3_project / v3_machine["source"]["path"]
        v3_candidate = root / "完整 v3 candidate.md"
        v3_candidate.write_text(
            v3_source.read_text(encoding="utf-8").replace(
                selected_quote,
                selected_quote + "这句补充把既有证据与当前选择直接连接起来。",
                1,
            ),
            encoding="utf-8",
        )
        v3_impact = root / "完整 v3 impact.json"
        v3_prepared = prepare_revision(
            str(v3_project), str(v3_candidate), [selected_claim["claim_id"]], str(v3_impact)
        )
        assert v3_prepared["impact"]["resolved_claim_ids"] == [selected_claim["claim_id"]]
        v3_draft = record_draft(
            str(v3_project), str(v3_candidate), "full-v3-reviser", "full-v3-revision-run", str(v3_impact)
        )
        assert v3_draft["ok"], v3_draft
        v3_project_check = validate_project(str(v3_project))
        assert v3_project_check["ok"], v3_project_check

        meaning_project = bootstrap(root, "含义 例外")
        meaning_content = root / "含义 content bundle"
        write_review_bundle(meaning_project, meaning_content, "content")
        assert record_content_review(str(meaning_project), str(meaning_content))["stage"] == "copyedit_reviewing"
        meaning_copyedit = root / "含义 copyedit bundle"
        write_review_bundle(meaning_project, meaning_copyedit, "copyedit")
        adjudication = read_json(meaning_copyedit / "adjudication.json")
        meaning_claim_id = adjudication["decisions"][0]["claim_id"]
        adjudication["decisions"][0]["disposition"] = "meaning_sensitive"
        adjudication["decisions"][0]["reason"] = "修改可能改变角色语气，需要作者以风格约束明确批准。"
        write_json(meaning_copyedit / "adjudication.json", adjudication)
        meaning_recorded = record_copyedit_review(str(meaning_project), str(meaning_copyedit))
        assert meaning_recorded["stage"] == "human_decision_required", meaning_recorded
        meaning_next = next_machine(str(meaning_project))["machine"]
        assert meaning_next["allowed_next_actions"] == ["prepare-exceptions", "decide accept"]
        assert "decide reject" not in meaning_next["allowed_next_actions"]
        assert meaning_next["output"]["path"] == "copyedit/exceptions.json"
        assert meaning_next["schema"]["artifact"] == "copyedit-exceptions"
        prepared_exceptions = prepare_exceptions(str(meaning_project))
        assert prepared_exceptions["pending_claim_ids"] == [meaning_claim_id]
        exceptions = read_json(meaning_project / "copyedit" / "exceptions.json")
        exceptions["items"][0]["rationale"] = "保留该表达是已批准的克制叙述策略，不影响指代和因果理解。"
        exceptions["items"][0]["style_constraint"] = "语言克制"
        write_json(meaning_project / "copyedit" / "exceptions.json", exceptions)
        accepted = decide(str(meaning_project), "accept")
        assert accepted["ok"] and accepted["outcome"] == "meaning_exceptions_accepted", accepted

        legacy = root / "旧格式"
        assert init_project(str(legacy), "multi_agent")["ok"]
        (legacy / "story_spec.json").rename(legacy / "story_spec.yaml")
        legacy_check = validate_project(str(legacy))
        assert not legacy_check["ok"]
        assert any("migration" in item["hint"].casefold() or "schema" in item["hint"].casefold() for item in legacy_check["diagnostics"])

        command = [
            sys.executable,
            str(Path(__file__).parent / "loop_project.py"),
            "schema",
            "not-an-artifact",
        ]
        cli = subprocess.run(command, text=True, encoding="utf-8", capture_output=True, check=False)
        cli_output = json.loads(cli.stdout)
        assert cli.returncode == 1
        assert set(cli_output["diagnostics"][0]) == {"code", "json_pointer", "expected", "actual", "hint"}

        try:
            project_path("/tmp/loop-short-story-posix-path-that-does-not-exist")
        except ProjectError as exc:
            assert set(exc.diagnostic) == {"code", "json_pointer", "expected", "actual", "hint"}
        else:
            raise AssertionError("unavailable POSIX path must fail with a structured diagnostic")

    print(json.dumps({
        "ok": True,
        "agent_dx": "passed",
        "schema_version": SCHEMA_VERSION,
        "reference_claim_contract_version": REFERENCE_CLAIM_CONTRACT_VERSION,
        "handoff_stages": ["revision_required", "human_decision_required", "copyedit_reviewing"],
        "platform": sys.platform,
    }, ensure_ascii=False))


if __name__ == "__main__":
    run()
