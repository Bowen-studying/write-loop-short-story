from __future__ import annotations

from pathlib import Path
from typing import Any

from .model import CONTENT_ROLES, COPYEDIT_ROLES, ProjectError, SCHEMA_VERSION, result
from .storage import content_hash, file_hash, read_json, relative_to_project, resolve_inside, write_json


MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1


def _artifact_provenance(name: str, value: Any) -> list[dict[str, str]]:
    provenance: list[dict[str, str]] = []
    if not isinstance(value, dict):
        return provenance
    reviewer = value.get("reviewer")
    if isinstance(reviewer, dict):
        provenance.append({
            "artifact": name,
            "role": str(value.get("role", "")),
            "instance_id": str(reviewer.get("instance_id", "")),
            "run_id": str(reviewer.get("run_id", "")),
            "independence": str(reviewer.get("independence", "")),
        })
    if name == "comparison.json":
        for vote in value.get("votes", []) if isinstance(value.get("votes"), list) else []:
            if not isinstance(vote, dict):
                continue
            provenance.append({
                "artifact": name,
                "role": str(vote.get("role", "")),
                "instance_id": str(vote.get("instance_id", "")),
                "run_id": str(vote.get("run_id", "")),
                "independence": str(vote.get("independence", "")),
            })
    return provenance


def write_review_manifest(
    project: Path,
    source: Path,
    directory: Path,
    phase: str,
    draft_rel: str,
    draft_path: Path,
) -> tuple[Path, str]:
    """Record an exact-byte import; no semantic normalization is permitted here."""
    files: list[dict[str, Any]] = []
    provenance: list[dict[str, str]] = []
    for path in sorted(directory.glob("*.json")):
        if path.name == MANIFEST_NAME:
            continue
        source_path = source / path.name
        if not source_path.is_file() or file_hash(source_path) != file_hash(path):
            raise ProjectError(f"review import changed raw agent output bytes: {path.name}")
        value = read_json(path)
        files.append({
            "path": path.name,
            "sha256": file_hash(path),
            "bytes": path.stat().st_size,
            "schema_version": value.get("schema_version") if isinstance(value, dict) else None,
        })
        provenance.extend(_artifact_provenance(path.name, value))
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "manifest_version": MANIFEST_VERSION,
        "kind": "review_bundle",
        "phase": phase,
        "bundle": relative_to_project(project, directory),
        "draft": draft_rel,
        "draft_fingerprint": content_hash(draft_path),
        "files": files,
        "provenance": provenance,
    }
    manifest_path = directory / MANIFEST_NAME
    if manifest_path.exists():
        raise ProjectError(f"refusing to overwrite immutable review manifest: {manifest_path}")
    write_json(manifest_path, manifest)
    return manifest_path, file_hash(manifest_path)


def review_import_details(project: Path, manifest_path: Path) -> dict[str, Any]:
    manifest = read_json(manifest_path)
    return {
        "phase": manifest["phase"],
        "review": manifest["bundle"],
        "manifest": relative_to_project(project, manifest_path),
        "manifest_hash": file_hash(manifest_path),
        "draft": manifest["draft"],
        "draft_fingerprint": manifest["draft_fingerprint"],
    }


def _validate_manifest(project: Path, event: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    details = event.get("details")
    detail_keys = {"phase", "review", "manifest", "manifest_hash", "draft", "draft_fingerprint"}
    if not isinstance(details, dict) or set(details) != detail_keys:
        return result(False, [f"review import event {event.get('index')} has an invalid manifest reference"])
    try:
        review = resolve_inside(project, details["review"])
        manifest_path = resolve_inside(project, details["manifest"])
        draft = resolve_inside(project, details["draft"])
    except ProjectError as exc:
        return result(False, [str(exc)])
    if manifest_path != review / MANIFEST_NAME:
        errors.append(f"review import event {event['index']} manifest is outside its bundle")
    if not manifest_path.is_file() or file_hash(manifest_path) != details["manifest_hash"]:
        errors.append(f"review manifest is missing or stale: {details['manifest']}")
        return result(False, errors)
    manifest = read_json(manifest_path)
    keys = {
        "schema_version", "manifest_version", "kind", "phase", "bundle", "draft",
        "draft_fingerprint", "files", "provenance",
    }
    if not isinstance(manifest, dict) or set(manifest) != keys:
        return result(False, [f"review manifest shape is invalid: {details['manifest']}"])
    if (
        manifest.get("schema_version") != SCHEMA_VERSION
        or manifest.get("manifest_version") != MANIFEST_VERSION
        or manifest.get("kind") != "review_bundle"
        or manifest.get("phase") != details["phase"]
        or manifest.get("bundle") != details["review"]
        or manifest.get("draft") != details["draft"]
        or manifest.get("draft_fingerprint") != details["draft_fingerprint"]
    ):
        errors.append(f"review manifest metadata is stale: {details['manifest']}")
    if not draft.is_file() or content_hash(draft) != details["draft_fingerprint"]:
        errors.append(f"review manifest draft snapshot is stale: {details['draft']}")
    phase = details.get("phase")
    required = set(f"{role}.json" for role in (CONTENT_ROLES if phase == "content" else COPYEDIT_ROLES))
    if phase == "content":
        required.add("literary-gates.json")
    if phase == "copyedit":
        required.add("adjudication.json")
    files = manifest.get("files")
    if not isinstance(files, list):
        errors.append(f"review manifest files must be an array: {details['manifest']}")
        files = []
    recorded_names: list[str] = []
    actual_provenance: list[dict[str, str]] = []
    for index, item in enumerate(files, start=1):
        if not isinstance(item, dict) or set(item) != {"path", "sha256", "bytes", "schema_version"}:
            errors.append(f"review manifest file {index} has an invalid shape")
            continue
        name = item.get("path")
        if not isinstance(name, str) or Path(name).name != name or name == MANIFEST_NAME:
            errors.append(f"review manifest file {index} path is invalid")
            continue
        recorded_names.append(name)
        path = review / name
        if not path.is_file() or file_hash(path) != item.get("sha256") or path.stat().st_size != item.get("bytes"):
            errors.append(f"immutable review artifact is missing or stale: {details['review']}/{name}")
            continue
        value = read_json(path)
        schema_version = value.get("schema_version") if isinstance(value, dict) else None
        if item.get("schema_version") != schema_version or schema_version != SCHEMA_VERSION:
            errors.append(f"review artifact schema is stale: {details['review']}/{name}")
        actual_provenance.extend(_artifact_provenance(name, value))
    actual_names = sorted(path.name for path in review.glob("*.json") if path.name != MANIFEST_NAME)
    if sorted(recorded_names) != actual_names or len(recorded_names) != len(set(recorded_names)):
        errors.append(f"review manifest file inventory is stale: {details['review']}")
    if not required.issubset(set(recorded_names)):
        errors.append(f"review manifest omits required artifacts: {sorted(required - set(recorded_names))}")
    allowed = set(required) | {"comparison.json"}
    if phase == "content":
        cold_names = sorted(name for name in recorded_names if name.startswith("cold-reader-") and name.endswith(".json"))
        expected_cold = [f"cold-reader-{index}.json" for index in range(1, len(cold_names) + 1)]
        if len(cold_names) not in {2, 3} or cold_names != expected_cold:
            errors.append("content review manifest must contain exactly 2-3 contiguous cold-reader-N.json artifacts")
        allowed.update(cold_names)
        expected_inputs = {f"review-input-cold-reader-{index}.json" for index in range(1, len(cold_names) + 1)}
        if not expected_inputs.issubset(set(recorded_names)):
            errors.append("content review manifest omits cold-reader input contracts")
        allowed.update(expected_inputs)
    unexpected = set(recorded_names) - allowed
    if unexpected:
        errors.append(f"review manifest contains unexpected artifacts: {sorted(unexpected)}")
    if manifest.get("provenance") != actual_provenance:
        errors.append(f"review manifest provenance is stale: {details['manifest']}")
    return result(not errors, errors, review=details["review"], provenance=actual_provenance)


def validate_review_history(
    project: Path,
    events: list[dict[str, Any]],
    allowed_unledgered: set[str] | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    reviews: list[str] = []
    provenance: list[dict[str, str]] = []
    for event in events:
        if event.get("kind") != "review_bundle_imported":
            continue
        check = _validate_manifest(project, event)
        errors.extend(check["errors"])
        if check["ok"]:
            reviews.append(check["review"])
            provenance.extend(check["provenance"])
    if len(reviews) != len(set(reviews)):
        errors.append("a review bundle is referenced by more than one import event")
    review_root = project / "reviews"
    actual = sorted(
        relative_to_project(project, path)
        for path in review_root.iterdir()
        if path.is_dir()
    ) if review_root.is_dir() else []
    if sorted(reviews) != actual:
        missing = sorted(set(actual) - set(reviews) - (allowed_unledgered or set()))
        stale = sorted(set(reviews) - set(actual))
        if missing:
            errors.append(f"review directories lack ledger-backed manifests: {missing}")
        if stale:
            errors.append(f"ledger references missing review directories: {stale}")
    return result(not errors, errors, reviews=len(reviews), provenance=provenance)


def validate_lock_history(project: Path, events: list[dict[str, Any]]) -> dict[str, Any]:
    errors: list[str] = []
    referenced: list[str] = []
    for event in events:
        if event.get("kind") != "content_quality_finished":
            continue
        lock_rel = event.get("patch", {}).get("copyedit_lock")
        fingerprint = event.get("details", {}).get("lock_fingerprint")
        if not isinstance(lock_rel, str) or not isinstance(fingerprint, str):
            errors.append(f"content quality event {event.get('index')} lacks a lock fingerprint")
            continue
        referenced.append(lock_rel)
        path = resolve_inside(project, lock_rel)
        if not path.is_file() or file_hash(path) != fingerprint:
            errors.append(f"historical copyedit lock is missing or stale: {lock_rel}")
    lock = project / "copyedit" / "lock.json"
    if lock.is_file() and relative_to_project(project, lock) not in referenced:
        errors.append("copyedit/lock.json is not referenced by the ledger")
    return result(not errors, errors, locks=len(referenced))


def historical_review_provenance(
    project: Path,
    events: list[dict[str, Any]],
    allowed_unledgered: set[str] | None = None,
) -> set[tuple[str, str]]:
    check = validate_review_history(project, events, allowed_unledgered)
    if not check["ok"]:
        raise ProjectError("; ".join(check["errors"]))
    return {
        (item["instance_id"], item["run_id"])
        for item in check["provenance"]
        if item.get("instance_id") and item.get("run_id")
    }
