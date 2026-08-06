from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Callable

from .agent_dx import (
    artifact_schema,
    next_machine,
    prepare_exceptions,
    prepare_review,
    prepare_revision,
    scaffold_architecture,
)
from .model import ENTRY_MODES, EXECUTION_MODES, ProjectError, result
from .schemas import validate_architecture, validate_concepts, validate_draft, validate_spec
from .storage import project_path
from .workflow import (
    approve,
    decide,
    init_project,
    record_content_review,
    record_copyedit_review,
    record_draft,
    release,
    status,
    validate_project,
)


def emit(value: Any) -> int:
    print(json.dumps(value, ensure_ascii=False, indent=2))
    return 0 if isinstance(value, dict) and value.get("ok") else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="loop-short-story deterministic project kernel")
    commands = parser.add_subparsers(dest="command", required=True)

    init = commands.add_parser("init")
    init.add_argument("project")
    init.add_argument("--execution-mode", choices=EXECUTION_MODES, default="multi_agent")
    init.add_argument("--entry-mode", choices=ENTRY_MODES, default="new_idea")

    validate = commands.add_parser("validate")
    validate.add_argument("kind", choices=("concepts", "spec", "architecture", "draft", "project"))
    validate.add_argument("project")
    validate.add_argument("artifact", nargs="?")

    approval = commands.add_parser("approve")
    approval.add_argument("kind", choices=("spec", "architecture"))
    approval.add_argument("project")

    draft = commands.add_parser("record-draft")
    draft.add_argument("project")
    draft.add_argument("candidate")
    draft.add_argument("--author-instance-id", required=True)
    draft.add_argument("--author-run-id", required=True)
    draft.add_argument("--impact")

    review = commands.add_parser("record-review")
    review.add_argument("phase", choices=("content", "copyedit"))
    review.add_argument("project")
    review.add_argument("directory")

    decision = commands.add_parser("decide")
    decision.add_argument("project")
    decision.add_argument("decision", choices=("approve-fallback", "accept", "reject"))

    state = commands.add_parser("status")
    state.add_argument("project")
    state.add_argument("--repair-cache", action="store_true")

    publish = commands.add_parser("release")
    publish.add_argument("project")
    publish.add_argument("metadata")

    schema = commands.add_parser("schema")
    schema.add_argument("artifact")

    scaffold = commands.add_parser("scaffold")
    scaffold.add_argument("kind", choices=("architecture",))
    scaffold.add_argument("project")
    scaffold.add_argument("--output")

    prepare = commands.add_parser("prepare-review")
    prepare.add_argument("phase", choices=("content", "copyedit"))
    prepare.add_argument("project")
    prepare.add_argument("role")
    prepare.add_argument("--instance-id")
    prepare.add_argument("--run-id")
    prepare.add_argument("--output")
    prepare.add_argument("--bundle")

    prepare_revision_command = commands.add_parser("prepare-revision")
    prepare_revision_command.add_argument("project")
    prepare_revision_command.add_argument("candidate")
    prepare_revision_command.add_argument("--claim-id", action="append", required=True)
    prepare_revision_command.add_argument("--output")

    prepare_exceptions_command = commands.add_parser("prepare-exceptions")
    prepare_exceptions_command.add_argument("project")
    prepare_exceptions_command.add_argument("--output")

    next_command = commands.add_parser("next")
    next_command.add_argument("project")
    next_command.add_argument("--machine", action="store_true", required=True)
    return parser


def dispatch(args: argparse.Namespace) -> dict[str, Any]:
    if args.command == "init":
        return init_project(args.project, args.execution_mode, args.entry_mode)
    if args.command == "approve":
        return approve(args.project, args.kind)
    if args.command == "record-draft":
        return record_draft(
            args.project, args.candidate, args.author_instance_id, args.author_run_id, args.impact
        )
    if args.command == "record-review":
        handler: Callable[[str, str], dict[str, Any]] = (
            record_content_review if args.phase == "content" else record_copyedit_review
        )
        return handler(args.project, args.directory)
    if args.command == "decide":
        return decide(args.project, args.decision)
    if args.command == "status":
        return status(args.project, args.repair_cache)
    if args.command == "release":
        return release(args.project, args.metadata)
    if args.command == "schema":
        return result(True, artifact=args.artifact, schema=artifact_schema(args.artifact))
    if args.command == "scaffold":
        return scaffold_architecture(args.project, args.output)
    if args.command == "prepare-review":
        return prepare_review(
            args.phase,
            args.project,
            args.role,
            args.instance_id,
            args.run_id,
            args.output,
            args.bundle,
        )
    if args.command == "prepare-revision":
        return prepare_revision(args.project, args.candidate, args.claim_id, args.output)
    if args.command == "prepare-exceptions":
        return prepare_exceptions(args.project, args.output)
    if args.command == "next":
        return next_machine(args.project)
    project = project_path(args.project)
    if args.kind == "concepts":
        from .storage import load_state

        state = load_state(project)
        return validate_concepts(project / "concepts.json", state["execution_mode"])
    if args.kind == "spec":
        return validate_spec(project / "story_spec.json")
    if args.kind == "architecture":
        return validate_architecture(project / "architecture.json", project / "story_spec.json")
    if args.kind == "draft":
        if not args.artifact:
            raise ProjectError("validate draft needs an artifact path")
        from pathlib import Path

        return validate_draft(Path(args.artifact).expanduser().resolve())
    return validate_project(args.project)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="strict")
    try:
        return emit(dispatch(build_parser().parse_args(argv)))
    except ProjectError as exc:
        value = result(False, [str(exc)])
        value["diagnostics"] = [exc.diagnostic]
        return emit(value)


if __name__ == "__main__":
    sys.exit(main())
