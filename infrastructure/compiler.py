"""Run the complete requirement compiler in one process using the existing passes."""

from importlib import import_module
import json
from pathlib import Path

from infrastructure.utils.presentation.console import show_panel
from infrastructure.utils.presentation.logging import console_log
from infrastructure.utils import budget
from infrastructure.utils.files import save_json
from infrastructure.utils.snapshots import MANIFEST, restore_snapshot, save_snapshot, snapshot_root, stage_index


class Compiler:
    """Own shared paths, configuration, and results for one compilation."""

    def __init__(self, input_dir: Path, output_dir: Path, model_log: bool = False, port: int = 3000,
            snapshots: bool = False) -> None:
        if not 1 <= port <= 65535:
            raise ValueError("Backend port must be between 1 and 65535")
        self.input_dir = Path(input_dir).expanduser().resolve()
        self.output_dir = Path(output_dir).expanduser().resolve()
        self.arc_dir = self.output_dir / ".arc"
        self.model_log = model_log
        self.port = port
        self.artifacts: dict[str, object] = {}
        self.current_stage: str | None = None
        self.report = {"status": "NOT_STARTED", "stages": {}}
        # Off by default: the platform runs one full pass and evaluates the output
        # directory, so per-pass copies there would only cost disk and time.
        self.snapshots = snapshots
        self.snapshot_dir = snapshot_root(self.output_dir)
        self.resumed_from: dict | None = None

    @property
    def deployable(self) -> bool:
        """Report whether the generated application can be built and served.

        The platform treats a nonzero agent exit as a crash and does not evaluate the
        generated application. Unmet acceptance tests are a quality signal, not proof
        that the application is unusable: stage 12 can leave one requirement's scenario
        failing while the application still builds and serves every page. Those passes
        report `COMPLETED_WITH_FAILURES` and must still exit zero so the platform runs
        its own evaluation.

        A stage that raised, or a recorded application build that failed, has no
        deployable result and keeps the failing exit code.
        """
        for stage in self.report["stages"].values():
            if stage["status"] in {"FAILED", "INTERRUPTED", "BUDGET_STOPPED"}:
                return False
            build = (stage.get("verification") or {}).get("build")
            if isinstance(build, dict) and build.get("status") == "FAILED":
                return False
        return True

    def _run(self, module: str, function: str, *arguments, **options):
        """Call a pass directly, preserving its stage identity and error traceback."""
        self.current_stage = module + ".py"
        with console_log(self.output_dir, stage=self.current_stage,
                model_log=self.model_log, debug_model_io=self.model_log):
            try:
                result = getattr(import_module(module), function)(*arguments, **options)
            except BaseException as error:
                self.report["status"] = ("INTERRUPTED" if isinstance(error, KeyboardInterrupt)
                    else "BUDGET_STOPPED" if isinstance(error, budget.BudgetStop) else "FAILED")
                self.report["stages"][module] = {"status": self.report["status"], "error": str(error)}
                save_json(self.arc_dir / "compilation.json", self.report)
                raise
            status = result.get("status", "GREEN") if isinstance(result, dict) else "GREEN"
            self.report["stages"][module] = {"status": status}
            if isinstance(result, dict):
                for key in ("failures", "verification"):
                    if key in result:
                        self.report["stages"][module][key] = result[key]
            save_json(self.arc_dir / "compilation.json", self.report)
            return result

    # (module, function, artifact key, argument roles). Roles name the compiler paths a
    # pass receives in order; the pipeline is data so a resumed run follows the same order.
    def resume(self, source: Path, stage: str) -> Path:
        """Continue a pipeline from `stage` using another run's results up to the pass before it.

        The source is either a snapshot directory written by an earlier run, or that
        run's output directory, in which case its snapshot of the preceding pass is used.
        Passes before `stage` are not re-run: their files come from the snapshot and their
        statuses from the source's report, so comparisons isolate the passes that changed.
        """
        start = stage_index(self.STAGES, stage)
        if start == 0:
            raise ValueError("Resume from pass 00 is a full run; omit --resume-from")
        previous = self.STAGES[start - 1][0]
        source = Path(source).expanduser().resolve()
        snapshot = source if (source / MANIFEST).is_file() else snapshot_root(source) / previous
        if not snapshot.is_dir():
            raise ValueError(f"No snapshot of {previous} for {source}. Runs made before snapshots "
                "existed need scripts/reconstruct_snapshot.py first.")
        manifest = json.loads((snapshot / MANIFEST).read_text(encoding="utf-8"))
        if manifest.get("stage") != previous:
            raise ValueError(f"Snapshot {snapshot} is after {manifest.get('stage')}, not {previous}")
        prior_report = snapshot / ".arc/compilation.json"
        prior = json.loads(prior_report.read_text(encoding="utf-8")).get("stages", {}) if prior_report.is_file() else {}
        restore_snapshot(snapshot, self.output_dir)
        prior = {module: prior.get(module, {"status": "GREEN"}) for module, *_rest in self.STAGES[:start]}
        self.resumed_from = {"source": str(snapshot), "stage": self.STAGES[start][0],
            "reconstructed": bool(manifest.get("reconstructed")), "source_commit": manifest.get("commit")}
        return self.compile(start=start, prior=prior)

    STAGES = (
        ("00_project_initialization", "project_initialization", "project_files", ("output",)),
        ("01_explore_requirement", "explore_requirement", "requirements", ("input", "arc")),
        ("02_build_db_schema", "build_db_schema", "db_schema", ("arc",)),
        ("03_infer_db_obligations", "infer_db_obligations", "db_obligations", ("arc",)),
        ("04_check_db_obligations", "check_db_obligations", "db_obligations", ("arc",)),
        ("05_implement_db", "implement_db", "db_implementations", ("arc",)),
        ("06_design_backend_apis", "design_backend_apis", "backend_apis", ("arc",)),
        ("07_check_backend_apis", "check_backend_apis", "backend_apis", ("arc",)),
        ("08_implement_backend_tdd", "implement_backend_tdd", "backend_checks", ("arc",)),
        ("09_design_ui", "design_frontend_ui", "ui_design", ("input", "arc")),
        ("10_implement_ui", "implement_frontend_ui", "ui_checks", ("input", "arc")),
        ("11_design_frontend_triggers", "design_frontend_triggers", "frontend_triggers", ("input", "arc")),
        ("12_implement_frontend_tdd", "implement_frontend_triggers", "frontend_e2e", ("input", "arc")),
    )

    def compile(self, start: int = 0, prior: dict | None = None) -> Path:
        """Execute the 13 compilation passes in order and return the generated application directory.

        `start` skips the passes before that index, whose results must already be in the
        output directory; `prior` carries their recorded statuses into the report so a
        resumed run still reports all 13 passes. A snapshot of the output directory is
        saved after every pass, so any later run can resume from it.
        """
        if not 0 <= start < len(self.STAGES):
            raise ValueError(f"Resume stage must be between 0 and {len(self.STAGES) - 1}")
        self.artifacts.clear()
        self.report = {"status": "RUNNING", "stages": dict(prior or {})}
        if start:
            self.report["resumed_from"] = self.resumed_from
        show_panel("Requirement compiler | Pipeline",
            f"Input: {self.input_dir}\nOutput: {self.output_dir}\nPasses: 13"
            + (f"\nResumed at pass {start:02d} from {self.resumed_from['source']}" if start else "")
            + f"\nDetailed model logs: {'enabled' if self.model_log else 'disabled'}")
        paths = {"input": self.input_dir, "arc": self.arc_dir, "output": self.output_dir}
        requirement = self.input_dir / "requirements.yaml"
        requirement_bytes = requirement.stat().st_size if requirement.is_file() else 0
        for module, function, key, roles in self.STAGES[start:]:
            options = {"port": self.port} if module == "00_project_initialization" else {}
            try:
                budget.begin_pass(module, requirement_bytes)
            except budget.BudgetStop as error:
                # Stopping before the pass leaves the previous snapshot as the resume point.
                self.current_stage = module + ".py"
                self.report["status"] = "BUDGET_STOPPED"
                self.report["stages"][module] = {"status": "BUDGET_STOPPED", "error": str(error)}
                save_json(self.arc_dir / "compilation.json", self.report)
                raise
            try:
                self.artifacts[key] = self._run(module, function, *(paths[role] for role in roles), **options)
            finally:
                budget.end_pass()
            if self.snapshots:
                save_snapshot(self.output_dir, self.snapshot_dir, module)
        self.current_stage = None
        incomplete = [stage for stage, result in self.report["stages"].items()
            if result["status"] in {"FAILED", "COMPLETED_WITH_FAILURES"}]
        self.report["status"] = "COMPLETED_WITH_FAILURES" if incomplete else "GREEN"
        save_json(self.arc_dir / "compilation.json", self.report)
        show_panel("[DONE] Requirement compilation | " + self.report["status"],
            f"Application: {self.output_dir}\nReport: {self.arc_dir / 'compilation.json'}"
            + ("\nIncomplete stages: " + ", ".join(incomplete) if incomplete else ""),
            tone="error" if incomplete else "success")
        return self.output_dir
