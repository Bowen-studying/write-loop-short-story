from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .model import ENTRY_MODES, INITIAL_STATE, ProjectError, SCHEMA_VERSION


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def value_hash(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def file_hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise ProjectError(f"cannot hash {path}: {exc}") from exc


def content_hash(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProjectError(f"cannot read {path}: {exc}") from exc
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def read_json(path: Path) -> Any:
    try:
        # Accept Windows-authored UTF-8 BOM JSON without changing raw evidence
        # bytes, which manifests continue to hash directly from disk.
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise ProjectError(f"missing JSON artifact: {path}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise ProjectError(f"invalid JSON artifact {path}: {exc}") from exc


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def project_path(raw: str) -> Path:
    path = Path(raw).expanduser().resolve()
    if not path.exists() or not path.is_dir():
        raise ProjectError(f"project directory does not exist: {path}")
    return path


def relative_to_project(project: Path, path: Path) -> str:
    try:
        return str(path.resolve().relative_to(project.resolve())).replace("\\", "/")
    except ValueError as exc:
        raise ProjectError(f"artifact must be inside project: {path}") from exc


def resolve_inside(project: Path, raw: str | None) -> Path:
    if not raw:
        raise ProjectError("artifact path is not recorded")
    path = (project / raw).resolve()
    try:
        path.relative_to(project.resolve())
    except ValueError as exc:
        raise ProjectError(f"artifact escapes project: {raw}") from exc
    return path


def copy_immutable(source: Path, destination: Path) -> None:
    source = source.expanduser().resolve()
    if not source.is_file():
        raise ProjectError(f"source file does not exist: {source}")
    if destination.exists():
        raise ProjectError(f"refusing to overwrite immutable artifact: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def copy_tree_immutable(source: Path, destination: Path, required: tuple[str, ...]) -> None:
    source = source.expanduser().resolve()
    if not source.is_dir():
        raise ProjectError(f"review source directory does not exist: {source}")
    if destination.exists():
        raise ProjectError(f"refusing to overwrite immutable review: {destination}")
    destination.mkdir(parents=True)
    for name in required:
        candidate = source / name
        if not candidate.is_file():
            raise ProjectError(f"review bundle is missing {name}")
        shutil.copyfile(candidate, destination / name)


def _ledger_path(project: Path) -> Path:
    return project / "ledger.jsonl"


def _apply_patch(state: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    output = json.loads(json.dumps(state))
    for key, value in patch.items():
        if key == "approvals":
            approvals = output.setdefault("approvals", {})
            if not isinstance(value, dict):
                raise ProjectError("ledger approvals patch must be an object")
            approvals.update(value)
        else:
            output[key] = value
    return output


def replay_ledger(project: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    path = _ledger_path(project)
    if not path.is_file():
        raise ProjectError(f"missing project ledger: {path}")
    state: dict[str, Any] = {}
    events: list[dict[str, Any]] = []
    previous: str | None = None
    for index, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            event = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProjectError(f"ledger line {index} is invalid JSON: {exc}") from exc
        required = {"schema_version", "index", "at", "kind", "previous_hash", "patch", "details", "hash"}
        if not isinstance(event, dict) or set(event) != required:
            raise ProjectError(f"ledger line {index} has an invalid event shape")
        if event["schema_version"] != SCHEMA_VERSION or event["index"] != len(events):
            raise ProjectError(f"ledger line {index} has an invalid schema or index")
        if event["previous_hash"] != previous:
            raise ProjectError(f"ledger line {index} breaks the hash chain")
        unsigned = {key: value for key, value in event.items() if key != "hash"}
        if value_hash(unsigned) != event["hash"]:
            raise ProjectError(f"ledger line {index} fingerprint is stale")
        if not isinstance(event["patch"], dict) or not isinstance(event["details"], dict):
            raise ProjectError(f"ledger line {index} patch and details must be objects")
        state = _apply_patch(state, event["patch"])
        events.append(event)
        previous = event["hash"]
    if not events:
        raise ProjectError("project ledger is empty")
    state["ledger_tail_hash"] = previous
    return state, events


def sync_state_cache(project: Path, state: dict[str, Any]) -> None:
    write_json(project / "state.json", state)


def load_state(project: Path, require_cache_match: bool = True) -> dict[str, Any]:
    state, _ = replay_ledger(project)
    cache_path = project / "state.json"
    if cache_path.exists():
        cached = read_json(cache_path)
        if require_cache_match and cached != state:
            raise ProjectError("state.json is a stale cache; run status --repair-cache")
    elif require_cache_match:
        raise ProjectError("state.json cache is missing; run status --repair-cache")
    return state


def append_event(project: Path, kind: str, patch: dict[str, Any], details: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        state, events = replay_ledger(project)
        previous = events[-1]["hash"]
        index = len(events)
    except ProjectError:
        if _ledger_path(project).exists():
            raise
        state = {}
        previous = None
        index = 0
    event = {
        "schema_version": SCHEMA_VERSION,
        "index": index,
        "at": now(),
        "kind": kind,
        "previous_hash": previous,
        "patch": patch,
        "details": details or {},
    }
    event["hash"] = value_hash(event)
    path = _ledger_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(canonical_json(event) + "\n")
    state = _apply_patch(state, patch)
    state["ledger_tail_hash"] = event["hash"]
    sync_state_cache(project, state)
    return state


def initialize_ledger(project: Path, execution_mode: str, entry_mode: str = "new_idea") -> dict[str, Any]:
    if _ledger_path(project).exists():
        raise ProjectError(f"project already has a ledger: {_ledger_path(project)}")
    initial = json.loads(json.dumps(INITIAL_STATE))
    initial["execution_mode"] = execution_mode
    if entry_mode not in ENTRY_MODES:
        raise ProjectError(f"entry_mode must be one of {ENTRY_MODES}")
    initial["entry_mode"] = entry_mode
    return append_event(
        project,
        "project_initialized",
        initial,
        {"format": "append_only_hash_chain", "entry_mode": entry_mode},
    )


def story_body(text: str) -> tuple[str, bool]:
    lines = text.replace("\r\n", "\n").splitlines()
    has_title = bool(lines and re.match(r"^#\s+\S", lines[0]))
    body = "\n".join(lines[1:] if has_title else lines).strip()
    return body, has_title


def body_paragraphs(text: str) -> list[str]:
    body, _ = story_body(text)
    return [item.strip() for item in re.split(r"\n\s*\n", body) if item.strip()]


def paragraph_sentences(paragraph: str) -> list[str]:
    parts = re.split(r"(?<=[。！？!?；;])(?:[”’」』])?", paragraph)
    return [item.strip() for item in parts if item.strip()]


def body_sentence_count(text: str) -> int:
    return sum(len(paragraph_sentences(item)) for item in body_paragraphs(text))


def draft_sentence(text: str, paragraph: int, sentence: int) -> str | None:
    paragraphs = body_paragraphs(text)
    if paragraph < 1 or paragraph > len(paragraphs):
        return None
    sentences = paragraph_sentences(paragraphs[paragraph - 1])
    if sentence < 1 or sentence > len(sentences):
        return None
    return sentences[sentence - 1]


def nonspace_characters(text: str) -> int:
    body, _ = story_body(text)
    return len(re.sub(r"\s+", "", body))


def extract_numbers(text: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?(?:%|％)?", text)


def exact_duplicate_ratio(text: str) -> float:
    body, _ = story_body(text)
    compact_body = re.sub(r"\s+", "", body)
    if not compact_body:
        return 0.0
    sentence_pattern = re.compile(r"[^。！？!?；;\r\n]+[。！？!?；;][”’」』\"]?")
    sentences: list[tuple[str, int]] = []
    complete_chars = 0
    fragment_chars = len(compact_body)
    for match in sentence_pattern.finditer(body):
        raw = re.sub(r"\s+", "", match.group(0))
        core = re.sub(r"[。！？!?；;][”’」』\"]?$", "", raw)
        # One-character beats and unterminated fragments are not sentences for
        # duplicate accounting and may not dilute repeated prose.
        if len(core) < 2:
            continue
        normalized = re.sub(r"\s+", "", core)
        sentences.append((normalized, len(raw)))
        complete_chars += len(raw)
        fragment_chars -= len(raw)
    fragment_ratio = max(0, fragment_chars) / len(compact_body)
    if not sentences:
        return fragment_ratio
    seen: set[str] = set()
    duplicate_chars = 0
    duplicate_sentences = 0
    for normalized, raw_length in sentences:
        if normalized in seen:
            duplicate_chars += raw_length
            duplicate_sentences += 1
        else:
            seen.add(normalized)
    character_ratio = duplicate_chars / complete_chars if complete_chars else 0.0
    sentence_ratio = duplicate_sentences / len(sentences)
    return max(character_ratio, sentence_ratio, fragment_ratio)


def draft_location(text: str, paragraph: int, sentence: int, quote: str) -> bool:
    value = draft_sentence(text, paragraph, sentence)
    return value is not None and quote in value


def replace_exact_changes(source: str, changes: list[dict[str, str]]) -> str:
    candidate = source
    for index, change in enumerate(changes, start=1):
        before = change.get("before")
        after = change.get("after")
        if not isinstance(before, str) or not before or not isinstance(after, str) or before == after:
            raise ProjectError(f"change {index} needs distinct non-empty before and after text")
        if candidate.count(before) != 1:
            raise ProjectError(f"change {index} before text must occur exactly once in the evolving draft")
        candidate = candidate.replace(before, after, 1)
    return candidate
