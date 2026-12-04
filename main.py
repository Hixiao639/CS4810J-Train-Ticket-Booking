"""Compile a requirement directory into an executable application."""

import argparse
import sys
from pathlib import Path


def configure_console() -> None:
    """Print log lines as UTF-8 even when the platform pipes output on a legacy code page."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001 - console setup must never stop compilation
            pass


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Read public options and validate paths before compilation."""
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("requirement_path", type=Path,
        help="Requirement directory containing requirements.yaml and reference assets")
    parser.add_argument("-o", "--output-dir", type=Path, required=True,
        help="Directory for the generated application and .arc artifacts")
    parser.add_argument("--model-log", "--debug-model-io", dest="model_log", action="store_true",
        help="Accepted for compatibility; model usage is always shown")
    parser.add_argument("--port", type=int, default=3000,
        help="Accepted for compatibility; the generated application reads PORT at runtime")
    # Competition runs may pass extra options (for example `--type web`); ignore them instead of
    # exiting with a usage error before any work starts.
    args, unknown = parser.parse_known_args(argv)
    if unknown:
        print(f"Ignoring unrecognised arguments: {unknown}", file=sys.stderr, flush=True)
    try:
        if not 1 <= args.port <= 65535:
            raise ValueError("--port must be between 1 and 65535")
        requirement = args.requirement_path.expanduser().resolve()
        output = args.output_dir.expanduser().resolve()
        if not requirement.is_dir():
            raise ValueError(f"Input directory does not exist: {requirement}")
        if not (requirement / "requirements.yaml").is_file():
            raise ValueError(f"Missing requirement document: {requirement / 'requirements.yaml'}")
        if output.exists() and not output.is_dir():
            raise ValueError(f"Output must be a directory: {output}")
        if output == requirement or requirement in output.parents:
            raise ValueError("Output must not be the input directory or live inside it")
        args.requirement_path, args.output_dir = requirement, output
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return args


def main(argv: list[str] | None = None) -> None:
    configure_console()
    args = parse_args(argv)

    from appgen.compiler import Compiler, describe_environment, salvage
    from appgen.harness import FatalProviderError

    describe_environment(sys.argv, args.requirement_path, args.output_dir)
    compiler = Compiler(args.requirement_path, args.output_dir)
    try:
        code = compiler.compile()
    except FatalProviderError as error:
        print(f"Fatal provider error: {error}", file=sys.stderr, flush=True)
        raise SystemExit(1)
    except Exception as error:
        import traceback
        traceback.print_exc()
        print(f"Compilation failed: {error!r}", file=sys.stderr, flush=True)
        # Whatever was generated may still build; a nonzero exit would discard it.
        code = salvage(args.output_dir)
    raise SystemExit(code)


if __name__ == "__main__":
    main()
