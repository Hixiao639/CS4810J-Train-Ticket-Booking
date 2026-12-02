"""Compile a requirement directory into an executable application."""

import argparse
import os
from pathlib import Path
import sys

from infrastructure.compiler import Compiler
from infrastructure.utils.budget import BudgetStop
from infrastructure.utils.cli import resolve_directories
from infrastructure.utils.presentation.logging import configure_console


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Read public options and validate paths and the backend port before compilation."""
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("requirement_path", type=Path,
        help="Requirement directory containing requirements.yaml and reference assets")
    parser.add_argument("-o", "--output-dir", type=Path, required=True,
        help="Directory for the generated application and .arc artifacts")
    parser.add_argument("--model-log", "--debug-model-io", dest="model_log", action="store_true",
        help="Show detailed model I/O and save per-call prompt/response logs; usage and timing are always shown")
    parser.add_argument("--port", type=int, default=3000,
        help="Default generated backend port and frontend API proxy target (default: 3000)")
    parser.add_argument("--snapshots", action="store_true",
        help="After every pass, copy the output to <output>.snapshots/<pass>/ so later runs can resume")
    parser.add_argument("--resume-from", metavar="PASS",
        help="Start at this pass (e.g. 10) using --resume-source's results for every earlier pass")
    parser.add_argument("--resume-source", type=Path, metavar="DIR",
        help="Earlier output directory, or one of its snapshots, to resume from")
    # Competition runs may pass extra options (for example `--type web`); ignore them instead of
    # exiting with a usage error before any work starts.
    args, unknown = parser.parse_known_args(argv)
    if unknown:
        print(f"Ignoring unrecognised arguments: {unknown}", file=sys.stderr, flush=True)
    try:
        if not 1 <= args.port <= 65535:
            raise ValueError("--port must be between 1 and 65535")
        args.requirement_path, args.output_dir = resolve_directories(
            argparse.Namespace(input=args.requirement_path, output=args.output_dir))
        if not args.requirement_path.is_dir():
            raise ValueError(f"Input directory does not exist: {args.requirement_path}")
        if not (args.requirement_path / "requirements.yaml").is_file():
            raise ValueError(f"Missing requirement document: {args.requirement_path / 'requirements.yaml'}")
        if args.output_dir.exists() and not args.output_dir.is_dir():
            raise ValueError(f"Output must be a directory: {args.output_dir}")
        if (args.resume_from is None) != (args.resume_source is None):
            raise ValueError("--resume-from and --resume-source must be given together")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return args


def main(argv: list[str] | None = None) -> None:
    configure_console()
    args = parse_args(argv)
    if args.resume_from is None and os.getenv("BLUEPRINT", "1") != "0":
        # Tasks with a hand-written blueprint are generated file by file from it. A task
        # without one may still derive a blueprint at runtime; when that fails the compiler
        # reports a negative code and we fall through to the staged compiler below.
        from blueprint.compiler import Compiler as BlueprintCompiler, describe_environment, salvage
        from blueprint.harness import FatalProviderError
        describe_environment(sys.argv, args.requirement_path, args.output_dir)
        blueprint = BlueprintCompiler(args.requirement_path, args.output_dir)
        try:
            code = blueprint.compile()
        except FatalProviderError as error:
            print(f"Blueprint fatal provider error: {error}", file=sys.stderr, flush=True)
            raise SystemExit(1)
        except Exception as error:
            import traceback
            traceback.print_exc()
            print(f"Blueprint compilation failed: {error!r}", file=sys.stderr, flush=True)
            # Whatever was generated may still build; a nonzero exit would discard it.
            code = salvage(args.output_dir)
        if code >= 0:
            raise SystemExit(code)
    if args.resume_from is None:
        try:
            from blueprint.compiler import record_inputs
            record_inputs(args.requirement_path, args.output_dir)
        except Exception as error:  # noqa: BLE001 - recording must never stop compilation
            print(f"Input recording failed: {error}", file=sys.stderr)
    # A resumed run always snapshots, so its own passes can seed the next comparison.
    compiler = Compiler(args.requirement_path, args.output_dir, model_log=args.model_log, port=args.port,
        snapshots=args.snapshots or args.resume_from is not None)
    try:
        if args.resume_from is not None:
            compiler.resume(args.resume_source, args.resume_from)
        else:
            compiler.compile()
    except BudgetStop as error:
        stage = (compiler.current_stage or "").removesuffix(".py")
        print(f"{error}\nStopped before finishing {stage}. After raising the cap, resume with: "
            f"--resume-from {stage.split('_', 1)[0]} --resume-source {args.output_dir}", file=sys.stderr)
        raise SystemExit(75)
    except KeyboardInterrupt:
        print(f"Compilation interrupted at {compiler.current_stage or 'startup'}.", file=sys.stderr)
        raise SystemExit(130)
    except Exception as error:
        print(f"Compilation failed at {compiler.current_stage or 'startup'}: {error}", file=sys.stderr)
        raise SystemExit(1)
    if compiler.report["status"] == "COMPLETED_WITH_FAILURES":
        report = compiler.arc_dir / "compilation.json"
        if compiler.deployable:
            # Every pass ran and the application still builds, so the platform can
            # evaluate it. Unmet acceptance tests stay in the report; they are not a
            # crash, and a nonzero exit would make the platform skip the application.
            print(f"All passes completed with unmet acceptance checks. Report: {report}", file=sys.stderr)
        else:
            print(f"All passes completed but the application cannot be deployed. Report: {report}", file=sys.stderr)
            raise SystemExit(1)


if __name__ == "__main__":
    main()
