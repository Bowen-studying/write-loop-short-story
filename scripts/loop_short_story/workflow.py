from __future__ import annotations

import shutil
import re
from pathlib import Path
from typing import Any

from .evidence import analyze_content_bundle, analyze_copyedit_bundle
from .agent_dx import build_text_index, ensure_text_index, expand_reference_report, text_index_path
from .integrity import (
    historical_review_provenance,
    review_import_details,
    validate_lock_history,
    validate_review_history,
    write_review_manifest,
)
from .literary_gates import literary_bundle_names
from .model import (
    CONTENT_ROLES,
    COPYEDIT_ROLES,
    ENTRY_MODES,
    EXECUTION_MODES,
    ProjectError,
    SCHEMA_VERSION,
    result,
)
from .schemas import (
    architecture_fingerprint,
    architecture_template,
    concepts_template,
    spec_template,
    validate_architecture,
    validate_concepts,
    validate_draft,
    validate_impact,
    validate_spec,
)
from .storage import (
    append_event,
    body_paragraphs,
    body_sentence_count,
    content_hash,
    copy_immutable,
    copy_tree_immutable,
    extract_numbers,
    draft_sentence,
    file_hash,
    initialize_ledger,
    load_state,
    project_path,
    read_json,
    relative_to_project,
    replay_ledger,
    resolve_inside,
    sync_state_cache,
    value_hash,
    write_json,
)


def init_project(raw: str, execution_mode: str, entry_mode: str = "new_idea") -> dict[str, Any]:
    if execution_mode not in EXECUTION_MODES:
        raise ProjectError(f"execution_mode must be one of {EXECUTION_MODES}")
    if entry_mode not in ENTRY_MODES:
        raise ProjectError(f"entry_mode must be one of {ENTRY_MODES}")
    project = Path(raw).expanduser().resolve()
    if project.exists() and any(project.iterdir()):
        raise ProjectError(f"project directory must be empty: {project}")
    project.mkdir(parents=True, exist_ok=True)
    for name in ("drafts", "reviews", "copyedit", "release"):
        (project / name).mkdir()
    write_json(project / "concepts.json", concepts_template())
    write_json(project / "story_spec.json", spec_template())
    write_json(project / "architecture.json", architecture_template())
    write_json(project / "copyedit" / "exceptions.json", {"schema_version": SCHEMA_VERSION, "items": []})
    state = initialize_ledger(project, execution_mode, entry_mode)
    next_action = (
        "complete concepts.json, record the author's selection, then complete story_spec.json"
        if entry_mode == "new_idea"
        else "complete story_spec.json from the supplied material"
    )
    return result(True, project=str(project), state=state, next=next_action)


def _spec(project: Path) -> dict[str, Any]:
    path = project / "story_spec.json"
    if not path.is_file() and (project / "story_spec.yaml").exists():
        raise ProjectError(
            "legacy story_spec.yaml is not accepted",
            code="STORY_SPEC_FORMAT_MIGRATION_REQUIRED",
            json_pointer="/story_spec",
            expected="story_spec.json containing canonical JSON",
            actual="story_spec.yaml",
            hint="Move the JSON document to story_spec.json and explicitly reapprove spec and architecture.",
        )
    return read_json(path)


def _policy(project: Path) -> dict[str, int]:
    return _spec(project)["quality_policy"]


def approve(project_raw: str, kind: str) -> dict[str, Any]:
    project = project_path(project_raw)
    state = load_state(project)
    if kind == "spec":
        if state["stage"] not in {"initialized", "spec_approved"}:
            raise ProjectError(f"spec approval is not available from {state['stage']}")
        check = validate_spec(project / "story_spec.json")
        if not check["ok"]:
            return check
        concepts_fingerprint = None
        if state.get("entry_mode", "new_idea") == "new_idea":
            concepts_check = validate_concepts(project / "concepts.json", state["execution_mode"])
            if not concepts_check["ok"]:
                return result(False, ["concept selection must pass before StorySpec approval"] + concepts_check["errors"])
            concepts = read_json(project / "concepts.json")
            selected = next(
                item for item in concepts["candidates"]
                if item["id"] == concepts["selection"]["selected_id"]
            )
            if check["ok"] and _spec(project)["premise"]["reader_promise"] != selected["reader_promise"]:
                return result(False, ["StorySpec.reader_promise must exactly match the author-selected candidate"])
            concepts_fingerprint = concepts_check["fingerprint"]
        patch = {
            "stage": "spec_approved",
            "approvals": {
                "concepts": concepts_fingerprint,
                "spec": check["fingerprint"],
                "architecture": None,
            },
        }
        state = append_event(
            project,
            "spec_approved",
            patch,
            {"fingerprint": check["fingerprint"], "concepts_fingerprint": concepts_fingerprint},
        )
    elif kind == "architecture":
        if state["stage"] not in {"spec_approved", "architecture_approved"}:
            raise ProjectError(f"architecture approval is not available from {state['stage']}")
        spec_check = validate_spec(project / "story_spec.json")
        architecture_check = validate_architecture(project / "architecture.json", project / "story_spec.json")
        if not spec_check["ok"] or not architecture_check["ok"]:
            return result(False, spec_check["errors"] + architecture_check["errors"])
        if state["approvals"]["spec"] != spec_check["fingerprint"]:
            return result(False, ["StorySpec changed after approval; approve spec again"])
        fingerprint = architecture_fingerprint(project / "story_spec.json", project / "architecture.json")
        state = append_event(
            project,
            "architecture_approved",
            {"stage": "architecture_approved", "approvals": {"architecture": fingerprint}},
            {"fingerprint": fingerprint},
        )
    else:
        raise ProjectError("approval kind must be spec or architecture")
    return result(True, stage=state["stage"], approvals=state["approvals"])


def _approval_errors(project: Path, state: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if state.get("entry_mode", "new_idea") == "new_idea":
        concepts_check = validate_concepts(project / "concepts.json", state["execution_mode"])
        if not concepts_check["ok"]:
            errors.extend(concepts_check["errors"])
        elif state["approvals"].get("concepts") != concepts_check["fingerprint"]:
            errors.append("concept selection approval fingerprint is stale")
    spec_check = validate_spec(project / "story_spec.json")
    architecture_check = validate_architecture(project / "architecture.json", project / "story_spec.json")
    if not spec_check["ok"]:
        errors.extend(spec_check["errors"])
    elif state["approvals"].get("spec") != spec_check["fingerprint"]:
        errors.append("StorySpec approval fingerprint is stale")
    if not architecture_check["ok"]:
        errors.extend(architecture_check["errors"])
    else:
        current = architecture_fingerprint(project / "story_spec.json", project / "architecture.json")
        if state["approvals"].get("architecture") != current:
            errors.append("architecture approval fingerprint is stale")
    return errors


def validate_history(project: Path) -> dict[str, Any]:
    errors: list[str] = []
    state, events = replay_ledger(project)
    drafts = [event for event in events if event["kind"] == "draft_recorded"]
    expected_revision = 0
    for event in drafts:
        details = event["details"]
        required = {
            "revision", "draft", "fingerprint", "author_instance_id", "author_run_id",
            "kind", "layer", "source", "source_fingerprint", "impact_fingerprint",
        }
        if set(details) != required:
            errors.append(f"draft event {event['index']} manifest shape is invalid")
            continue
        if details["revision"] != expected_revision:
            errors.append("draft revision sequence is not contiguous")
        expected_revision += 1
        path = resolve_inside(project, details["draft"])
        if not path.is_file() or content_hash(path) != details["fingerprint"]:
            errors.append(f"immutable draft snapshot is missing or stale: {details['draft']}")
        else:
            index_path = text_index_path(path)
            expected_index = build_text_index(project, details["draft"], path)
            if not index_path.is_file() or read_json(index_path) != expected_index:
                errors.append(f"immutable draft text index is missing or stale: {relative_to_project(project, index_path)}")
        if not details["author_instance_id"] or not details["author_run_id"]:
            errors.append(f"draft event {event['index']} lacks author provenance")
        if details["source"]:
            source = resolve_inside(project, details["source"])
            if not source.is_file() or content_hash(source) != details["source_fingerprint"]:
                errors.append(f"draft event {event['index']} source snapshot is stale")
    review_history = validate_review_history(project, events)
    lock_history = validate_lock_history(project, events)
    errors.extend(review_history["errors"])
    errors.extend(lock_history["errors"])
    return result(
        not errors,
        errors,
        drafts=len(drafts),
        reviews=review_history.get("reviews", 0),
        locks=lock_history.get("locks", 0),
        state=state,
    )


def _validate_revision_claim_links(project: Path, state: dict[str, Any], impact_path: Path) -> dict[str, Any]:
    impact = read_json(impact_path)
    review = resolve_inside(project, state.get("current_review"))
    claims: dict[str, dict[str, Any]] = {}
    for path in sorted(review.glob("*.json")):
        if path.name in {"adjudication.json", "comparison.json"}:
            continue
        value = read_json(path)
        if isinstance(value, dict) and value.get("claim_contract_version"):
            report_draft = resolve_inside(project, value.get("draft"))
            value = expand_reference_report(value, report_draft)
        for claim in value.get("claims", []) if isinstance(value, dict) else []:
            if isinstance(claim, dict) and isinstance(claim.get("id"), str):
                claims[claim["id"]] = claim
    kind = state.get("next_revision_kind")
    layer = state.get("next_layer")
    target = state.get("target_dimension")
    decisions: dict[str, str] = {}
    adjudication_path = review / "adjudication.json"
    if adjudication_path.is_file():
        adjudication = read_json(adjudication_path)
        decisions = {
            item.get("claim_id"): item.get("disposition")
            for item in adjudication.get("decisions", [])
            if isinstance(item, dict)
        }
    allowed: dict[str, dict[str, Any]] = {}
    for identifier, claim in claims.items():
        if kind == "repair":
            permitted = claim.get("verdict") == "fails" and claim.get("layer") == layer
        elif kind == "optimization":
            permitted = (
                claim.get("verdict") == "opportunity" and claim.get("safe_to_attempt") is True
                and claim.get("dimension") == target
            )
        elif kind == "copyedit":
            disposition = decisions.get(identifier)
            permitted = claim.get("dimension") == target and (
                disposition == "confirmed_must_fix"
                or (
                    claim.get("verdict") == "opportunity"
                    and claim.get("safe_to_attempt") is True
                    and disposition == "optional_style"
                )
            )
        else:
            permitted = False
        if permitted:
            allowed[identifier] = claim
    resolved = impact.get("resolved_claim_ids", [])
    errors: list[str] = []
    unknown = [identifier for identifier in resolved if identifier not in allowed]
    if unknown:
        errors.append(f"resolved_claim_ids are not eligible for the scheduled revision: {unknown}")
    used: set[str] = set()
    for index, change in enumerate(impact.get("changes", []), start=1):
        if not isinstance(change, dict):
            continue
        before = change.get("before", "")
        for identifier in change.get("claim_ids", []):
            claim = allowed.get(identifier)
            if claim is None:
                continue
            quote = claim.get("exact_quote", "")
            if not quote or (quote not in before and before not in quote):
                errors.append(f"change {index} does not overlap the evidence sentence for claim {identifier}")
            used.add(identifier)
    unused = set(resolved) - used
    if unused:
        errors.append(f"every resolved claim must be bound to at least one exact change: {sorted(unused)}")
    return result(not errors, errors, eligible_claim_ids=sorted(allowed))


def record_draft(
    project_raw: str,
    candidate_raw: str,
    author_instance_id: str,
    author_run_id: str,
    impact_raw: str | None = None,
) -> dict[str, Any]:
    project = project_path(project_raw)
    state = load_state(project)
    if not author_instance_id.strip() or not author_run_id.strip():
        raise ProjectError("author instance_id and run_id are required")
    approval_errors = _approval_errors(project, state)
    if approval_errors:
        return result(False, approval_errors)
    candidate = Path(candidate_raw).expanduser().resolve()
    draft_check = validate_draft(candidate)
    if not draft_check["ok"]:
        return draft_check
    candidate_fingerprint = content_hash(candidate)
    impact_fingerprint_requested = (
        file_hash(Path(impact_raw).expanduser().resolve()) if impact_raw else None
    )
    _, prior_events = replay_ledger(project)
    for event in prior_events:
        if event["kind"] != "draft_recorded":
            continue
        details = event["details"]
        if (
            details.get("fingerprint") == candidate_fingerprint
            and details.get("author_instance_id") == author_instance_id.strip()
            and details.get("author_run_id") == author_run_id.strip()
            and details.get("impact_fingerprint") == impact_fingerprint_requested
        ):
            return result(
                True,
                stage=state["stage"],
                draft=str(resolve_inside(project, details["draft"])),
                revision=details["revision"],
                kind=details["kind"],
                idempotent=True,
            )
    initial = state["stage"] == "architecture_approved" and state["revision"] == -1
    revision_stages = {"revision_required", "copyedit_revision_required"}
    if not initial and state["stage"] not in revision_stages:
        raise ProjectError(f"draft cannot be recorded from stage {state['stage']}")
    if initial:
        kind = "initial"
        layer = None
        target = None
        source_rel = None
        source_fingerprint = None
        impact_fingerprint = None
        if impact_raw:
            raise ProjectError("initial draft must not include a revision impact")
    else:
        kind = state["next_revision_kind"]
        layer = state["next_layer"]
        target = state["target_dimension"]
        source_rel = state["current_draft"]
        source = resolve_inside(project, source_rel)
        if not impact_raw:
            raise ProjectError("revised draft needs an exhaustive revision impact file")
        impact_path = Path(impact_raw).expanduser().resolve()
        impact_check = validate_impact(impact_path, source, candidate, kind, layer, target)
        if not impact_check["ok"]:
            return impact_check
        link_check = _validate_revision_claim_links(project, state, impact_path)
        if not link_check["ok"]:
            return link_check
        if kind == "copyedit":
            lock_candidate_check = _validate_candidate_against_lock(project, state, candidate)
            if not lock_candidate_check["ok"]:
                return lock_candidate_check
        source_fingerprint = content_hash(source)
        impact_fingerprint = file_hash(impact_path)
    revision = state["revision"] + 1
    destination = project / "drafts" / f"v{revision}.md"
    if destination.exists():
        if content_hash(destination) != content_hash(candidate):
            raise ProjectError(f"refusing to overwrite immutable artifact: {destination}")
    else:
        copy_immutable(candidate, destination)
    ensure_text_index(project, relative_to_project(project, destination), destination)
    patch: dict[str, Any] = {
        "revision": revision,
        "current_draft": relative_to_project(project, destination),
        "current_draft_kind": kind,
        "current_review": None,
        "stage": "copyedit_reviewing" if kind == "copyedit" else "content_reviewing",
        "next_layer": None,
        "next_revision_kind": None,
        "target_dimension": target,
    }
    if kind == "repair":
        patch["repair_count"] = state["repair_count"] + 1
    elif kind == "optimization":
        patch["optimization_count"] = state["optimization_count"] + 1
    elif kind == "copyedit":
        patch["copyedit_count"] = state["copyedit_count"] + 1
    details = {
        "revision": revision,
        "draft": patch["current_draft"],
        "fingerprint": content_hash(destination),
        "author_instance_id": author_instance_id.strip(),
        "author_run_id": author_run_id.strip(),
        "kind": kind,
        "layer": layer,
        "source": source_rel,
        "source_fingerprint": source_fingerprint,
        "impact_fingerprint": impact_fingerprint,
    }
    state = append_event(project, "draft_recorded", patch, details)
    return result(True, stage=state["stage"], draft=str(destination), revision=revision, kind=kind)


def _protected_facts(project: Path) -> list[str]:
    spec = _spec(project)
    architecture = read_json(project / "architecture.json")
    facts = [
        spec["protagonist"]["identity"],
        spec["premise"]["ending_strategy"],
        architecture["promise"]["decisive_test"]["required_conclusion"],
        architecture["promise"]["decisive_test"]["decisive_support"],
        architecture["character"]["decisive_choice"],
        architecture["character"]["settlement"],
    ]
    for loop in architecture["loops"]:
        facts.extend((loop["resolution"], loop["decisive_test"]["required_conclusion"]))
    for item in architecture["continuity"]:
        facts.append(f"{item['subject']}={item['states'][-1]['value']}")
    return list(dict.fromkeys(facts))


def _semantic_anchors(project: Path, state: dict[str, Any]) -> list[dict[str, Any]]:
    protected_dimensions = {
        "causal_logic", "information_progression", "opening_conversion", "promise_payoff",
        "protagonist_agency", "emotional_impact", "ending_aftertaste",
    }
    review = resolve_inside(project, state["best_review"])
    draft_text = resolve_inside(project, state["best_draft"]).read_text(encoding="utf-8")
    anchors: list[dict[str, Any]] = []
    seen: set[tuple[int, int, str]] = set()
    for path in review.glob("*.json"):
        if path.name in {"comparison.json", "adjudication.json"}:
            continue
        value = read_json(path)
        for claim in value.get("claims", []) if isinstance(value, dict) else []:
            if (
                not isinstance(claim, dict)
                or claim.get("verdict") != "supports"
                or claim.get("dimension") not in protected_dimensions
            ):
                continue
            location = claim.get("location", {})
            key = (location.get("paragraph"), location.get("sentence"), claim.get("exact_quote"))
            if key in seen:
                continue
            seen.add(key)
            source_sentence = draft_sentence(
                draft_text, location.get("paragraph", 0), location.get("sentence", 0)
            )
            if source_sentence is None:
                continue
            anchors.append({
                "claim_id": claim["id"],
                "dimension": claim["dimension"],
                "location": location,
                "exact_quote": source_sentence,
                "quote_fingerprint": value_hash(source_sentence),
            })
    return anchors


def _protected_literals(project: Path, text: str) -> list[dict[str, Any]]:
    literals: list[str] = []
    for fact in _protected_facts(project):
        if fact in text:
            literals.append(fact)
            continue
        matches: list[str] = []
        for token in re.findall(r"[\u4e00-\u9fffA-Za-z0-9]{2,}", fact):
            upper = min(len(token), 12)
            for length in range(upper, 1, -1):
                found = False
                for start in range(0, len(token) - length + 1):
                    candidate = token[start:start + length]
                    if candidate in text:
                        matches.append(candidate)
                        found = True
                        break
                if found:
                    break
        if matches:
            literals.append(max(matches, key=len))
    return [
        {"text": literal, "source_count": text.count(literal), "fingerprint": value_hash(literal)}
        for literal in dict.fromkeys(literals)
    ]


def _enter_copyedit(project: Path, state: dict[str, Any], reason: str) -> dict[str, Any]:
    best = resolve_inside(project, state["best_draft"])
    text = best.read_text(encoding="utf-8")
    lock = {
        "schema_version": SCHEMA_VERSION,
        "content_draft": state["best_draft"],
        "content_fingerprint": content_hash(best),
        "content_review": state["best_review"],
        "spec_fingerprint": state["approvals"]["spec"],
        "architecture_fingerprint": state["approvals"]["architecture"],
        "paragraph_count": len(body_paragraphs(text)),
        "sentence_count": body_sentence_count(text),
        "protected_numbers": extract_numbers(text),
        "protected_facts": _protected_facts(project),
        "protected_anchors": _semantic_anchors(project, state),
        "protected_literals": _protected_literals(project, text),
    }
    lock_path = project / "copyedit" / "lock.json"
    write_json(lock_path, lock)
    patch = {
        "stage": "copyedit_reviewing",
        "current_draft": state["best_draft"],
        "current_review": None,
        "current_draft_kind": "content_locked",
        "copyedit_lock": relative_to_project(project, lock_path),
        "quality_stop_reason": reason,
        "next_layer": None,
        "next_revision_kind": None,
        "target_dimension": None,
        "target_opportunity_id": None,
    }
    return append_event(project, "content_quality_finished", patch, {"reason": reason, "lock_fingerprint": file_hash(lock_path)})


def _schedule_revision(
    project: Path,
    state: dict[str, Any],
    kind: str,
    layer: str,
    target: str | None,
    phase: str,
    opportunity_id: str | None = None,
) -> dict[str, Any]:
    attempted = list(state.get("attempted_opportunity_ids", []))
    if phase == "content" and kind == "optimization":
        if not opportunity_id:
            raise ProjectError("content optimization needs a scoped opportunity id")
        if opportunity_id in attempted:
            raise ProjectError(f"content optimization opportunity was already attempted: {opportunity_id}")
        attempted.append(opportunity_id)
    patch = {
        "stage": "copyedit_revision_required" if phase == "copyedit" else "revision_required",
        "next_revision_kind": kind,
        "next_layer": layer,
        "target_dimension": target,
        "target_opportunity_id": opportunity_id,
        "attempted_opportunity_ids": attempted,
        "pending_decision": None,
    }
    return append_event(
        project,
        "revision_scheduled",
        patch,
        {
            "phase": phase,
            "kind": kind,
            "layer": layer,
            "target": target,
            "opportunity_id": opportunity_id,
        },
    )


def _scoped_opportunity_id(review_rel: str, claim_id: str) -> str:
    """Identify an opportunity within its immutable review snapshot."""
    return f"{review_rel}#{claim_id}"


def _failed_opportunity_patch(state: dict[str, Any]) -> dict[str, Any]:
    opportunity_id = state.get("target_opportunity_id")
    failed = list(state.get("failed_opportunity_ids", []))
    if opportunity_id and opportunity_id not in failed:
        failed.append(opportunity_id)
    return {"failed_opportunity_ids": failed, "target_opportunity_id": None}


def _analyze_best_content_review(project: Path, state: dict[str, Any]) -> dict[str, Any]:
    if not state.get("best_draft") or not state.get("best_review"):
        raise ProjectError("content quality routing needs a recorded best draft and review")
    draft = resolve_inside(project, state["best_draft"])
    check = analyze_content_bundle(
        resolve_inside(project, state["best_review"]),
        state["best_draft"],
        draft,
        state["execution_mode"],
        _policy(project),
    )
    if not check["ok"] or not check["qualified"]:
        raise ProjectError("recorded best content review is no longer a qualified canonical bundle")
    if check["total_score"] != state.get("best_score") or check["scores"] != state.get("best_scores"):
        raise ProjectError("recorded best content score does not match its immutable review bundle")
    return check


def _route_best_content_quality(
    project: Path,
    state: dict[str, Any],
    check: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply the only legal stop/continue rules to the current best content draft."""
    policy = _policy(project)
    check = check or _analyze_best_content_review(project, state)
    if not check.get("ok") or not check.get("qualified"):
        raise ProjectError("content quality routing requires a qualified best review")
    if check["total_score"] != state.get("best_score") or check["scores"] != state.get("best_scores"):
        raise ProjectError("content routing input does not match the recorded best score")
    if check["stretch_reached"]:
        return _enter_copyedit(project, state, "stretch_target_reached")
    if state["optimization_count"] >= policy["max_optimization_rounds"]:
        return _enter_copyedit(project, state, "optimization_budget_exhausted")

    attempted = set(state.get("attempted_opportunity_ids", []))
    remaining = [
        (opportunity, _scoped_opportunity_id(state["best_review"], opportunity["id"]))
        for opportunity in check["safe_opportunities"]
        if _scoped_opportunity_id(state["best_review"], opportunity["id"]) not in attempted
    ]
    if not remaining:
        reason = (
            "no_safe_optimization_opportunity"
            if not check["safe_opportunities"]
            else "no_untried_safe_optimization_opportunity"
        )
        return _enter_copyedit(project, state, reason)

    opportunity, opportunity_id = remaining[0]
    return _schedule_revision(
        project,
        state,
        "optimization",
        opportunity["layer"],
        opportunity["dimension"],
        "content",
        opportunity_id,
    )


def _store_review(project: Path, source: Path, phase: str, state: dict[str, Any], comparison: bool) -> Path:
    round_number = state["review_round"] + 1
    destination = project / "reviews" / f"{phase}-r{round_number}-v{state['revision']}"
    roles = tuple(CONTENT_ROLES if phase == "content" else COPYEDIT_ROLES)
    required = tuple(f"{role}.json" for role in roles)
    if phase == "content":
        required += literary_bundle_names(source)
    if phase == "copyedit":
        required += ("adjudication.json",)
    if comparison:
        required += ("comparison.json",)
    if not source.is_dir():
        raise ProjectError(f"review source directory does not exist: {source}")
    for name in required:
        if not (source / name).is_file():
            raise ProjectError(f"review bundle is missing {name}")
    manifest_path = destination / "manifest.json"
    if destination.exists():
        if manifest_path.exists():
            for name in required:
                source_file = source / name
                destination_file = destination / name
                if not destination_file.is_file() or file_hash(source_file) != file_hash(destination_file):
                    raise ProjectError(f"completed review import cannot be resumed safely: {destination}")
        else:
            # A process may stop between individual immutable copies and the
            # manifest write. Resume only byte-identical files and copy only
            # missing members; never overwrite a conflicting partial import.
            for name in required:
                source_file = source / name
                destination_file = destination / name
                if destination_file.exists():
                    if not destination_file.is_file() or file_hash(source_file) != file_hash(destination_file):
                        raise ProjectError(f"incomplete review import cannot be resumed safely: {destination}")
                else:
                    copy_immutable(source_file, destination_file)
    else:
        copy_tree_immutable(source, destination, required)
    draft_path = resolve_inside(project, state["current_draft"])
    if manifest_path.exists():
        manifest_hash = file_hash(manifest_path)
        existing = read_json(manifest_path)
        if (
            existing.get("phase") != phase
            or existing.get("draft") != state["current_draft"]
            or existing.get("draft_fingerprint") != content_hash(draft_path)
        ):
            raise ProjectError(f"interrupted review manifest does not match the current import: {manifest_path}")
    else:
        manifest_path, manifest_hash = write_review_manifest(
            project, source, destination, phase, state["current_draft"], draft_path
        )
    details = review_import_details(project, manifest_path)
    if details["manifest_hash"] != manifest_hash:
        raise ProjectError("review manifest changed before ledger import")
    append_event(project, "review_bundle_imported", {}, details)
    return destination


def _recorded_provenance(
    project: Path,
    state: dict[str, Any],
    pending_phase: str | None = None,
) -> set[tuple[str, str]]:
    provenance: set[tuple[str, str]] = set()
    _, events = replay_ledger(project)
    for event in events:
        if event["kind"] == "draft_recorded":
            details = event["details"]
            instance_id = details.get("author_instance_id")
            run_id = details.get("author_run_id")
            if instance_id and run_id:
                provenance.add((instance_id, run_id))
    allowed: set[str] = set()
    if pending_phase:
        allowed.add(f"reviews/{pending_phase}-r{state['review_round'] + 1}-v{state['revision']}")
    provenance.update(historical_review_provenance(project, events, allowed))
    return provenance


def _previous_review_import(project: Path, source: Path, phase: str) -> dict[str, Any] | None:
    if not source.is_dir():
        return None
    _, events = replay_ledger(project)
    for event in events:
        if event["kind"] != "review_bundle_imported" or event["details"].get("phase") != phase:
            continue
        manifest_path = resolve_inside(project, event["details"].get("manifest"))
        if not manifest_path.is_file():
            continue
        manifest = read_json(manifest_path)
        files = manifest.get("files", [])
        if files and all(
            (source / item.get("path", "")).is_file()
            and file_hash(source / item["path"]) == item.get("sha256")
            for item in files if isinstance(item, dict)
        ):
            return event
    return None


def record_content_review(project_raw: str, review_raw: str) -> dict[str, Any]:
    project = project_path(project_raw)
    state = load_state(project)
    source = Path(review_raw).expanduser().resolve()
    prior = _previous_review_import(project, source, "content")
    if prior is not None:
        return result(
            True,
            stage=state["stage"],
            review=prior["details"]["review"],
            idempotent=True,
        )
    if state["stage"] != "content_reviewing":
        raise ProjectError(f"content review cannot be recorded from {state['stage']}")
    draft = resolve_inside(project, state["current_draft"])
    baseline = resolve_inside(project, state["best_draft"]) if state["current_draft_kind"] == "optimization" else None
    forbidden_provenance = _recorded_provenance(project, state, "content")
    check = analyze_content_bundle(
        source, state["current_draft"], draft, state["execution_mode"], _policy(project), baseline,
        state["target_dimension"], forbidden_provenance,
    )
    if not check["ok"]:
        return check
    destination = _store_review(project, source, "content", state, baseline is not None)
    check = analyze_content_bundle(
        destination, state["current_draft"], draft, state["execution_mode"], _policy(project), baseline,
        state["target_dimension"], forbidden_provenance,
    )
    if not check["ok"]:
        return check
    review_rel = relative_to_project(project, destination)
    policy = _policy(project)
    patch: dict[str, Any] = {"current_review": review_rel, "review_round": state["review_round"] + 1}
    current_kind = state["current_draft_kind"]

    if current_kind == "optimization":
        baseline_scores = state["best_scores"] or {}
        score_regressions = [dimension for dimension, score in check["scores"].items() if score < baseline_scores.get(dimension, -1)]
        target = state["target_dimension"]
        target_improved = target and check["scores"][target] > baseline_scores.get(target, -1)
        comparison = check["comparison"]
        rejected = (
            not check["qualified"] or not target_improved
            or comparison["preference"] != "candidate" or check["critical_regressions"]
            or any(dimension in {"opening_conversion", "causal_logic", "promise_payoff"} for dimension in score_regressions)
        )
        if rejected:
            patch.update({
                "current_draft": state["best_draft"],
                "current_review": state["best_review"],
                "current_draft_kind": "restored_best",
                **_failed_opportunity_patch(state),
            })
            state = append_event(project, "content_candidate_rejected", patch, {"candidate_review": review_rel})
            state = _route_best_content_quality(project, state)
            return result(True, stage=state["stage"], accepted=False, total_score=check["total_score"])
        if score_regressions or check["comparison"]["regressions"]:
            patch.update({
                "stage": "human_decision_required",
                "pending_decision": {
                    "kind": "content_tradeoff",
                    "candidate_draft": state["current_draft"],
                    "candidate_review": review_rel,
                    "regressions": sorted(set(score_regressions + check["comparison"]["regressions"])),
                    "score": check["total_score"],
                    "scores": check["scores"],
                },
            })
            state = append_event(project, "content_tradeoff_requested", patch)
            return result(True, stage=state["stage"], total_score=check["total_score"], pending_decision=state["pending_decision"])

    if not check["qualified"]:
        if current_kind == "optimization" and state["best_draft"]:
            patch.update({
                "current_draft": state["best_draft"],
                "current_review": state["best_review"],
                "current_draft_kind": "restored_best",
                **_failed_opportunity_patch(state),
            })
            state = append_event(project, "content_candidate_rejected", patch, {"candidate_review": review_rel})
            state = _route_best_content_quality(project, state)
        elif check["route"] == "premise":
            patch.update({"stage": "stopped", "quality_stop_reason": "premise_failure"})
            state = append_event(project, "content_stopped", patch)
        elif state["repair_count"] >= policy["max_repair_rounds"]:
            patch.update({"stage": "stopped", "quality_stop_reason": "repair_budget_exhausted"})
            state = append_event(project, "content_stopped", patch)
        else:
            state = append_event(project, "content_review_recorded", patch, {"score": check["total_score"]})
            state = _schedule_revision(project, state, "repair", check["route"] or "structure", None, "content")
        return result(True, stage=state["stage"], total_score=check["total_score"], qualified=False, route=check["route"])

    patch.update({
        "best_draft": state["current_draft"],
        "best_review": review_rel,
        "best_score": check["total_score"],
        "best_scores": check["scores"],
    })
    state = append_event(project, "content_review_recorded", patch, {"score": check["total_score"], "semantic_source": "agent_judgment"})
    state = _route_best_content_quality(project, state, check)
    return result(True, stage=state["stage"], total_score=check["total_score"], qualified=True, target_reached=check["target_reached"])


def _validate_lock(project: Path, state: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    path = resolve_inside(project, state["copyedit_lock"])
    lock = read_json(path)
    keys = {
        "schema_version", "content_draft", "content_fingerprint", "content_review", "spec_fingerprint",
        "architecture_fingerprint", "paragraph_count", "sentence_count", "protected_numbers", "protected_facts",
        "protected_anchors", "protected_literals",
    }
    if not isinstance(lock, dict) or set(lock) != keys:
        return result(False, [f"copyedit lock must contain exactly {sorted(keys)}"])
    baseline = resolve_inside(project, lock["content_draft"])
    if lock["schema_version"] != SCHEMA_VERSION or lock["content_fingerprint"] != content_hash(baseline):
        errors.append("copyedit lock content snapshot is stale")
    if lock["spec_fingerprint"] != state["approvals"]["spec"] or lock["architecture_fingerprint"] != state["approvals"]["architecture"]:
        errors.append("copyedit lock approvals are stale")
    text = baseline.read_text(encoding="utf-8")
    if lock["paragraph_count"] != len(body_paragraphs(text)) or lock["sentence_count"] != body_sentence_count(text):
        errors.append("copyedit lock coverage snapshot is stale")
    if lock["protected_numbers"] != extract_numbers(text) or lock["protected_facts"] != _protected_facts(project):
        errors.append("copyedit lock protected facts are stale")
    if lock["protected_anchors"] != _semantic_anchors(
        project, {**state, "best_review": lock["content_review"], "best_draft": lock["content_draft"]}
    ):
        errors.append("copyedit lock semantic anchors are stale")
    if lock["protected_literals"] != _protected_literals(project, text):
        errors.append("copyedit lock protected literals are stale")
    return result(not errors, errors, lock=lock, fingerprint=file_hash(path))


def _validate_candidate_against_lock(project: Path, state: dict[str, Any], candidate: Path) -> dict[str, Any]:
    lock_check = _validate_lock(project, state)
    if not lock_check["ok"]:
        return lock_check
    lock = lock_check["lock"]
    text = candidate.read_text(encoding="utf-8")
    errors: list[str] = []
    if len(body_paragraphs(text)) != lock["paragraph_count"] or body_sentence_count(text) != lock["sentence_count"]:
        errors.append("copyedit candidate changes locked paragraph or sentence structure")
    if extract_numbers(text) != lock["protected_numbers"]:
        errors.append("copyedit candidate changes locked numeric expressions")
    for anchor in lock["protected_anchors"]:
        location = anchor["location"]
        sentence = draft_sentence(text, location["paragraph"], location["sentence"])
        if sentence is None or value_hash(sentence) != anchor["quote_fingerprint"]:
            errors.append(
                f"copyedit candidate changes semantic evidence anchor {anchor['claim_id']} ({anchor['dimension']})"
            )
    for literal in lock["protected_literals"]:
        if text.count(literal["text"]) != literal["source_count"]:
            errors.append(f"copyedit candidate changes protected literal: {literal['text']}")
    return result(not errors, errors, lock_fingerprint=lock_check["fingerprint"])


def _finish_copyedit(project: Path, state: dict[str, Any], check: dict[str, Any], reason: str) -> dict[str, Any]:
    stage = "publication_ready" if check["independence_verified"] else "copyedit_approval_required"
    patch = {"stage": stage, "copyedit_stop_reason": reason, "pending_decision": None}
    if stage == "copyedit_approval_required":
        patch["pending_decision"] = {"kind": "fallback_approval"}
    return append_event(project, "copyedit_finished", patch, {"reason": reason, "independence_verified": check["independence_verified"]})


def record_copyedit_review(project_raw: str, review_raw: str) -> dict[str, Any]:
    project = project_path(project_raw)
    state = load_state(project)
    source = Path(review_raw).expanduser().resolve()
    prior = _previous_review_import(project, source, "copyedit")
    if prior is not None:
        return result(
            True,
            stage=state["stage"],
            review=prior["details"]["review"],
            idempotent=True,
        )
    if state["stage"] != "copyedit_reviewing":
        raise ProjectError(f"copyedit review cannot be recorded from {state['stage']}")
    lock_check = _validate_lock(project, state)
    if not lock_check["ok"]:
        return lock_check
    draft = resolve_inside(project, state["current_draft"])
    draft_lock_check = _validate_candidate_against_lock(project, state, draft)
    if not draft_lock_check["ok"]:
        return draft_lock_check
    candidate = state["current_draft_kind"] == "copyedit"
    baseline = resolve_inside(project, state["copyedit_best_draft"]) if candidate and state["copyedit_best_draft"] else None
    forbidden_provenance = _recorded_provenance(project, state, "copyedit")
    check = analyze_copyedit_bundle(
        source, state["current_draft"], draft, state["execution_mode"], _policy(project), baseline,
        state["target_dimension"], forbidden_provenance,
    )
    if not check["ok"]:
        return check
    destination = _store_review(project, source, "copyedit", state, baseline is not None)
    check = analyze_copyedit_bundle(
        destination, state["current_draft"], draft, state["execution_mode"], _policy(project), baseline,
        state["target_dimension"], forbidden_provenance,
    )
    if not check["ok"]:
        return check
    review_rel = relative_to_project(project, destination)
    policy = _policy(project)
    patch: dict[str, Any] = {"current_review": review_rel, "review_round": state["review_round"] + 1}
    if check["meaning_sensitive"]:
        patch.update({
            "stage": "human_decision_required",
            "pending_decision": {
                "kind": "meaning_sensitive",
                "claim_ids": [item["id"] for item in check["meaning_sensitive"]],
            },
        })
        state = append_event(project, "copyedit_meaning_decision_requested", patch)
        return result(True, stage=state["stage"], pending_decision=state["pending_decision"])

    if candidate and state["copyedit_best_scores"]:
        regressions = [dimension for dimension, score in check["scores"].items() if score < state["copyedit_best_scores"].get(dimension, -1)]
        target = state["target_dimension"]
        target_improved = target and check["scores"][target] > state["copyedit_best_scores"].get(target, -1)
        rejected = (
            not check["qualified"] or not target_improved or check["comparison"]["preference"] != "candidate"
            or regressions or check["new_regressions"] or check["comparison"]["regressions"]
        )
        if rejected:
            patch.update({
                "current_draft": state["copyedit_best_draft"],
                "current_review": state["copyedit_best_review"],
                "current_draft_kind": "copyedit_restored_best",
            })
            state = append_event(project, "copyedit_candidate_rejected", patch, {"candidate_review": review_rel})
            best_check = analyze_copyedit_bundle(
                resolve_inside(project, state["copyedit_best_review"]),
                state["copyedit_best_draft"],
                resolve_inside(project, state["copyedit_best_draft"]),
                state["execution_mode"],
                policy,
            )
            state = _finish_copyedit(project, state, best_check, "candidate_failed_blind_or_no_regression_gate")
            return result(True, stage=state["stage"], accepted=False)
        if regressions:
            patch.update({
                "stage": "human_decision_required",
                "pending_decision": {
                    "kind": "copyedit_tradeoff",
                    "candidate_draft": state["current_draft"],
                    "candidate_review": review_rel,
                    "regressions": regressions,
                    "score": check["total_score"],
                    "scores": check["scores"],
                },
            })
            state = append_event(project, "copyedit_tradeoff_requested", patch)
            return result(True, stage=state["stage"], pending_decision=state["pending_decision"])

    if check["qualified"]:
        patch.update({
            "copyedit_best_draft": state["current_draft"],
            "copyedit_best_review": review_rel,
            "copyedit_best_score": check["total_score"],
            "copyedit_best_scores": check["scores"],
        })
        state = append_event(project, "copyedit_review_recorded", patch, {"score": check["total_score"], "semantic_source": "agent_judgment"})
        if check["stretch_reached"]:
            state = _finish_copyedit(project, state, check, "stretch_target_reached")
        elif state["copyedit_count"] >= policy["max_copyedit_rounds"]:
            state = _finish_copyedit(project, state, check, "copyedit_budget_exhausted")
        elif not check["safe_opportunities"]:
            state = _finish_copyedit(project, state, check, "no_safe_copyedit_opportunity")
        else:
            opportunity = check["safe_opportunities"][0]
            state = _schedule_revision(project, state, "copyedit", "prose", opportunity["dimension"], "copyedit")
    else:
        state = append_event(project, "copyedit_review_recorded", patch, {"score": check["total_score"]})
        if state["copyedit_count"] >= policy["max_copyedit_rounds"]:
            state = append_event(
                project,
                "copyedit_human_required",
                {"stage": "human_decision_required", "copyedit_stop_reason": "copyedit_budget_exhausted"},
            )
        else:
            target = (
                check["confirmed_must_fix"][0]["dimension"]
                if check["confirmed_must_fix"] else min(check["scores"], key=check["scores"].get)
            )
            state = _schedule_revision(project, state, "copyedit", "prose", target, "copyedit")
    return result(True, stage=state["stage"], total_score=check["total_score"], qualified=check["qualified"])


def decide(project_raw: str, decision: str) -> dict[str, Any]:
    project = project_path(project_raw)
    state = load_state(project)
    pending = state.get("pending_decision")
    if state["stage"] == "copyedit_approval_required" and decision == "approve-fallback":
        state = append_event(project, "fallback_approved", {"stage": "publication_ready", "pending_decision": None})
        return result(True, stage=state["stage"], outcome="fallback_approved")
    if state["stage"] != "human_decision_required" or not isinstance(pending, dict):
        raise ProjectError("no human decision is pending")
    kind = pending.get("kind")
    if kind in {"content_tradeoff", "copyedit_tradeoff"}:
        if decision not in {"accept", "reject"}:
            raise ProjectError("tradeoff decision must be accept or reject")
        if decision == "accept":
            if kind == "content_tradeoff":
                patch = {
                    "best_draft": pending["candidate_draft"], "best_review": pending["candidate_review"],
                    "best_score": pending["score"], "best_scores": pending["scores"], "pending_decision": None,
                }
                state = append_event(project, "content_tradeoff_accepted", patch)
                state = _route_best_content_quality(project, state)
            else:
                patch = {
                    "copyedit_best_draft": pending["candidate_draft"], "copyedit_best_review": pending["candidate_review"],
                    "copyedit_best_score": pending["score"], "copyedit_best_scores": pending["scores"], "pending_decision": None,
                }
                state = append_event(project, "copyedit_tradeoff_accepted", patch)
                check = analyze_copyedit_bundle(
                    resolve_inside(project, state["copyedit_best_review"]), state["copyedit_best_draft"],
                    resolve_inside(project, state["copyedit_best_draft"]), state["execution_mode"], _policy(project),
                )
                state = _finish_copyedit(project, state, check, "human_accepted_tradeoff")
        else:
            if kind == "content_tradeoff":
                patch = {
                    "current_draft": state["best_draft"],
                    "current_review": state["best_review"],
                    "current_draft_kind": "restored_best",
                    "pending_decision": None,
                    **_failed_opportunity_patch(state),
                }
                state = append_event(project, "content_tradeoff_rejected", patch)
                state = _route_best_content_quality(project, state)
            else:
                patch = {"current_draft": state["copyedit_best_draft"], "current_review": state["copyedit_best_review"], "pending_decision": None}
                state = append_event(project, "copyedit_tradeoff_rejected", patch)
                check = analyze_copyedit_bundle(
                    resolve_inside(project, state["copyedit_best_review"]), state["copyedit_best_draft"],
                    resolve_inside(project, state["copyedit_best_draft"]), state["execution_mode"], _policy(project),
                )
                state = _finish_copyedit(project, state, check, "human_rejected_tradeoff")
        return result(True, stage=state["stage"], outcome=f"{kind}_{decision}")
    if kind == "meaning_sensitive":
        if decision != "accept":
            raise ProjectError("meaning-sensitive findings may only be accepted after explicit exceptions are recorded")
        exceptions = read_json(project / "copyedit" / "exceptions.json")
        if not isinstance(exceptions, dict) or set(exceptions) != {"schema_version", "items"} or exceptions.get("schema_version") != SCHEMA_VERSION:
            raise ProjectError("copyedit exceptions schema is invalid")
        items = exceptions.get("items")
        if not isinstance(items, list):
            raise ProjectError("copyedit exceptions items must be an array")
        recorded: set[str] = set()
        for index, item in enumerate(items, start=1):
            if not isinstance(item, dict) or set(item) != {"claim_id", "rationale", "style_constraint"}:
                raise ProjectError(f"copyedit exception {index} shape is invalid")
            if any(not isinstance(item[key], str) or not item[key].strip() for key in item):
                raise ProjectError(f"copyedit exception {index} fields must be non-empty")
            recorded.add(item["claim_id"])
        missing = set(pending["claim_ids"]) - recorded
        if missing:
            raise ProjectError(f"missing explicit style exceptions for claims: {sorted(missing)}")
        review = resolve_inside(project, state["current_review"])
        check = analyze_copyedit_bundle(
            review, state["current_draft"], resolve_inside(project, state["current_draft"]),
            state["execution_mode"], _policy(project),
        )
        if not check["ok"] or not check["qualified"]:
            return check
        patch = {
            "pending_decision": None,
            "copyedit_best_draft": state["current_draft"],
            "copyedit_best_review": state["current_review"],
            "copyedit_best_score": check["total_score"],
            "copyedit_best_scores": check["scores"],
        }
        state = append_event(project, "meaning_exceptions_accepted", patch)
        state = _finish_copyedit(project, state, check, "meaning_sensitive_style_exceptions_approved")
        return result(True, stage=state["stage"], outcome="meaning_exceptions_accepted")
    raise ProjectError(f"unsupported decision kind: {kind}")


def validate_project(project_raw: str, repair_cache: bool = False) -> dict[str, Any]:
    project = project_path(project_raw)
    try:
        state, _ = replay_ledger(project)
        if repair_cache:
            sync_state_cache(project, state)
        else:
            state = load_state(project)
    except ProjectError as exc:
        return result(False, [str(exc)])
    errors: list[str] = []
    if state.get("entry_mode", "new_idea") == "new_idea" and state["stage"] != "initialized":
        concepts_check = validate_concepts(project / "concepts.json", state["execution_mode"])
        if not concepts_check["ok"]:
            errors.extend(concepts_check["errors"])
        elif state["approvals"].get("concepts") != concepts_check["fingerprint"]:
            errors.append("concept selection approval fingerprint is stale")
    spec_path = project / "story_spec.json"
    if not spec_path.is_file() and (project / "story_spec.yaml").exists():
        errors.append("legacy story_spec.yaml requires explicit migration to story_spec.json and reapproval")
    spec_check = validate_spec(spec_path)
    if state["stage"] != "initialized":
        if not spec_check["ok"]:
            errors.extend(spec_check["errors"])
        elif state["approvals"].get("spec") != spec_check["fingerprint"]:
            errors.append("StorySpec approval fingerprint is stale")
    if state["stage"] not in {"initialized", "spec_approved"}:
        architecture_check = validate_architecture(project / "architecture.json", spec_path)
        if not architecture_check["ok"]:
            errors.extend(architecture_check["errors"])
        else:
            current = architecture_fingerprint(spec_path, project / "architecture.json")
            if state["approvals"].get("architecture") != current:
                errors.append("architecture approval fingerprint is stale")
    try:
        history = validate_history(project)
        errors.extend(history["errors"])
    except ProjectError as exc:
        history = result(False, [str(exc)])
        errors.extend(history["errors"])
    if state["current_draft"]:
        draft_check = validate_draft(resolve_inside(project, state["current_draft"]))
        errors.extend(draft_check["errors"])
    if state["copyedit_lock"]:
        try:
            lock_check = _validate_lock(project, state)
            errors.extend(lock_check["errors"])
        except ProjectError as exc:
            errors.append(str(exc))
    return result(not errors, errors, state=state, history=history)


def status(project_raw: str, repair_cache: bool = False) -> dict[str, Any]:
    check = validate_project(project_raw, repair_cache)
    if not check["ok"]:
        return check
    state = check["state"]
    return result(
        True,
        stage=state["stage"],
        execution_mode=state["execution_mode"],
        current_draft=state["current_draft"],
        best_score=state["best_score"],
        copyedit_best_score=state["copyedit_best_score"],
        next_layer=state["next_layer"],
        next_revision_kind=state["next_revision_kind"],
        target_dimension=state["target_dimension"],
        pending_decision=state["pending_decision"],
    )


def release(project_raw: str, metadata_raw: str) -> dict[str, Any]:
    project = project_path(project_raw)
    state = load_state(project)
    if state["stage"] != "publication_ready":
        raise ProjectError(f"release requires publication_ready, got {state['stage']}")
    project_check = validate_project(project_raw)
    if not project_check["ok"]:
        return project_check
    draft = resolve_inside(project, state["copyedit_best_draft"])
    lock_candidate_check = _validate_candidate_against_lock(project, state, draft)
    if not lock_candidate_check["ok"]:
        return lock_candidate_check
    metadata = read_json(Path(metadata_raw).expanduser().resolve())
    keys = {"titles", "recommended_title", "hook", "synopsis"}
    errors: list[str] = []
    if not isinstance(metadata, dict) or set(metadata) != keys:
        return result(False, [f"release metadata must contain exactly {sorted(keys)}"])
    titles = metadata.get("titles")
    if not isinstance(titles, list) or len(titles) != 3 or len(set(titles)) != 3 or any(not isinstance(item, str) or not item.strip() for item in titles):
        errors.append("release needs three distinct non-empty titles")
    elif any(not 2 <= len("".join(item.split())) <= 30 or "\n" in item for item in titles):
        errors.append("each release title must contain 2-30 non-whitespace characters on one line")
    if metadata.get("recommended_title") not in (titles or []):
        errors.append("recommended_title must be one of titles")
    hook = metadata.get("hook")
    if not isinstance(hook, str) or not 10 <= len("".join(hook.split())) <= 80 or "\n" in hook:
        errors.append("release hook must be a single line of 10-80 non-whitespace characters")
    synopsis = metadata.get("synopsis")
    if not isinstance(synopsis, str) or not 20 <= len("".join(synopsis.split())) <= 300:
        errors.append("release synopsis must contain 20-300 non-whitespace characters")
    if errors:
        return result(False, errors)
    final_path = project / "final.md"
    if final_path.exists():
        raise ProjectError(f"refusing to overwrite existing final: {final_path}")
    shutil.copyfile(draft, final_path)
    package = {
        "schema_version": SCHEMA_VERSION,
        **metadata,
        "theme": _spec(project)["premise"]["theme"],
        "final_file": "final.md",
        "final_fingerprint": content_hash(final_path),
        "content_quality": {
            "score": state["best_score"],
            "source": "agent_judgment",
            "stop_reason": state["quality_stop_reason"],
        },
        "fluency_quality": {
            "score": state["copyedit_best_score"],
            "source": "agent_judgment",
            "stop_reason": state["copyedit_stop_reason"],
        },
        "deterministic_validation": "passed",
    }
    write_json(project / "release" / "package.json", package)
    state = append_event(project, "released", {"stage": "complete", "final_file": "final.md"}, {"package_fingerprint": value_hash(package)})
    return result(True, stage=state["stage"], final=str(final_path), package=str(project / "release" / "package.json"))
