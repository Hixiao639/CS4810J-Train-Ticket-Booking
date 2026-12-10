"""Tests for runtime plan derivation (appgen/planner.py) and its integration.

Covers requirement digest extraction, plan linting, the single compile path, and
package assertions. All tests are offline and construct their own requirement
documents, so they run without the network or a real requirements.yaml.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import zipfile

from appgen.compiler import Compiler, Model, PlanDerivationError, _is_transient_error
from appgen.harness import verify_plan
from appgen.planner import (
    Digest,
    Plan,
    Requirement,
    Section,
    _reconcile_declared_roles,
    _hoist_layout_navigation,
    _reconcile_named_navigation,
    _named_navigation_labels,
    _nested_region_controls,
    declare_nested_region_controls,
    declare_nav_wraps_controls,
    contract_block,
    catalog_label_block,
    catalog_labels,
    digest_requirements,
    lint_plan,
    normalize_contracts,
    patch_plan,
    plan_markdown,
    seed_preconditions,
    sketch_architecture,
    split_plan_contracts,
    wire_vocabulary,
)
from scripts.package_agent import package
from scripts.audit_agent_zip import audit


def _write_requirements(directory: Path, yaml_text: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "requirements.yaml").write_text(yaml_text, encoding="utf-8")
    return directory


# A minimal, domain-neutral requirement document used across tests. It exercises both
# curly quotes (accessible names) and backticks (seed values) plus an image binding.
SAMPLE_YAML = """\
id: ROOT
name: Generic Document Workspace
description:
  text: |
    A document workspace. The home page shows a link named “All documents” and a
    button named “Create document”. The seed account is `admin` with password `secret`.
  image:
  - id: IMG-HOME
    reference: reference/home.png
    page: home
children:
- id: REQ-1
  name: Documents
  description:
    text: Documents are the core entity.
  children:
  - id: REQ-1.1
    name: Listing
    description:
      text: Listing documents.
    children:
    - id: REQ-1.1.1
      name: List Documents
      description:
        text: |-
          The home page shows a link named “All documents” and a button named “Create document”.
          The seed account is `admin`.
        image:
        - id: IMG-HOME
          reference: reference/home.png
          page: home
      scenarios:
      - id: SCN-1
        name: List documents - Scenario 1
        steps:
        - id: STEP-1
          Given: The visitor opens the home page.
          Then: The link named “All documents” is visible.
"""


class DigestExtractionTest(unittest.TestCase):
    def test_digest_extracts_quoted_values_routes_and_images(self):
        with tempfile.TemporaryDirectory() as directory:
            req_dir = _write_requirements(Path(directory), SAMPLE_YAML)
            digest = digest_requirements(req_dir)
            self.assertEqual(len(digest.requirements), 1)  # one leaf
            req = digest.requirements[0]
            self.assertEqual(req.id, "REQ-1.1.1")
            # Curly-quoted UI copy is captured.
            self.assertIn("All documents", req.quoted)
            self.assertIn("Create document", req.quoted)
            # Backticked seed values are captured.
            self.assertIn("admin", req.values)
            # Image -> page binding is captured.
            self.assertEqual(digest.pages["home"], ["reference/home.png"])
            self.assertEqual(digest.images[0]["page"], "home")

    def test_digest_supports_straight_quotes(self):
        # Some requirement documents quote UI copy with straight double quotes.
        straight = SAMPLE_YAML.replace("“", '"').replace("”", '"')
        with tempfile.TemporaryDirectory() as directory:
            digest = digest_requirements(_write_requirements(Path(directory), straight))
            req = digest.requirements[0]
            self.assertIn("All documents", req.quoted)
            self.assertIn("Create document", req.quoted)

    def test_digest_captures_unquoted_alert_messages(self):
        from appgen.planner import _extract_quoted

        self.assertIn(
            "Enter your account",
            _extract_quoted("Then: Enter your account alert appears, Account remains visible."),
        )
        self.assertIn(
            "Enter your password",
            _extract_quoted("Then: Enter your password alert appears."),
        )
        self.assertIn(
            "Incorrect account or password",
            _extract_quoted("Then: Incorrect account or password alert appears."),
        )

    def test_digest_keeps_terminal_period_of_inline_messages(self):
        from appgen.planner import _extract_quoted

        self.assertIn(
            "Passenger added successfully.",
            _extract_quoted("Determine adds the passenger and shows Passenger added successfully. "
                            "Passport P20269996 is initially unused."),
        )
        self.assertIn(
            "Invalid email address format.",
            _extract_quoted("malformed email shows Invalid email address format.; malformed "
                            "mobile shows Invalid mobile number format."),
        )
        # A message stated as `<Message>. appears` keeps its own sentence period.
        self.assertIn(
            "Please select at least one passenger.",
            _extract_quoted("Then: Please select at least one passenger. appears and "
                            "confirmation does not open."),
        )
        self.assertIn(
            "Sorry, there are no tickets available for the selected ticket class.",
            _extract_quoted("Then: Sorry, there are no tickets available for the selected "
                            "ticket class. appears and confirmation does not open."),
        )
        # A message already quoted without its period is not duplicated with one.
        self.assertNotIn(
            "All documents.",
            _extract_quoted('The page shows All documents. The link named “All documents” is visible.'),
        )
        # Flattened scenario steps join lines with a newline and drop the Then: label.
        self.assertIn(
            "Sorry, there are no tickets available for the selected ticket class.",
            _extract_quoted("Click Place order.\nSorry, there are no tickets available for the "
                            "selected ticket class. appears and confirmation does not open."),
        )

    def test_behaviour_text_keeps_then_lines_by_dropping_seed_prerequisites(self):
        from appgen.planner import behaviour_text

        req = Requirement(
            id="REQ-1",
            name="Validate",
            text="",
            own_text="Validates.",
            steps=[
                "Given: The user signed in. Seed prerequisites (prepared before this scenario): "
                + '{"accounts": [' + '{"x": 1},' * 400 + "]}",
                "Then: Please select at least one passenger. appears.",
            ],
        )
        text = behaviour_text(req, 600)
        self.assertIn("Please select at least one passenger.", text)
        self.assertNotIn("Seed prerequisites", text)

    def test_digest_captures_explicit_role_annotations(self):
        from appgen.planner import _extract_roles

        text = ('Then: "Note archived"(role=status) appears with "Undo"(role=button); '
                '“Save draft”(role=button) is visible; "Note archived"(role=status) repeats.')
        self.assertEqual(
            _extract_roles(text),
            [("Note archived", "status"), ("Undo", "button"), ("Save draft", "button")],
        )

    def test_digest_captures_prose_named_surfaces(self):
        from appgen.planner import _extract_roles

        text = (
            "Password strength is a named region. Badge notification is the named status. "
            "Profile navigation and Activity navigation are separate named navigation. "
            "The selected-train information is a named region. "
            "Breadcrumb and Subcategories are named regions."
        )
        self.assertEqual(
            _extract_roles(text),
            [
                ("Password strength", "region"),
                ("Badge notification", "status"),
                ("Profile navigation", "navigation"),
                ("Activity navigation", "navigation"),
                ("Breadcrumb", "region"),
                ("Subcategories", "region"),
            ],
        )

    def test_digest_inherits_ancestor_ui_contracts(self):
        # Module-level descriptions carry shared UI contracts that leaves must see.
        with tempfile.TemporaryDirectory() as directory:
            digest = digest_requirements(_write_requirements(Path(directory), SAMPLE_YAML))
            # "Create document" appears only at REQ-1.1.1; "admin" at both root and leaf.
            leaf = digest.requirements[0]
            self.assertIn("Create document", leaf.quoted)


class WireContractDerivationTest(unittest.TestCase):
    """The seed JSON is the authoritative wire vocabulary; contracts travel with the plan."""

    YAML = """\
id: ROOT
name: Generic Passenger Workspace
description:
  text: |
    A workspace with passengers.
children:
  - id: REQ-1
    name: Passenger list
    description:
      text: |
        The page lists passengers.
    scenarios:
    - id: SCN-1
      name: List
      steps:
      - id: STEP-1
        Given: |
          Seed prerequisites (prepared before this scenario):
          {"accounts": [{"username": "demo", "passport": "P100", "verified": true}],
           "specific_identity": {"demo": {"mobile": "13800000000"}}}
        Then: The passenger row is visible.
    children: []
"""

    def _digest(self, directory: Path) -> Digest:
        return digest_requirements(_write_requirements(directory, self.YAML))

    def test_vocabulary_keeps_scalar_wire_keys_and_drops_containers(self):
        with tempfile.TemporaryDirectory() as directory:
            names = wire_vocabulary(self._digest(Path(directory)))
        self.assertIn("passport", names)
        self.assertIn("username", names)
        self.assertIn("mobile", names)
        self.assertNotIn("accounts", names)
        self.assertNotIn("specific_identity", names)

    def test_normalize_contracts_bounds_and_cleans_the_block(self):
        contracts = normalize_contracts({
            "entities": [{"name": "Passenger", "fields": ["id", "passport", "bad name", "passport"]}],
            "endpoints": [
                {"method": "get", "path": "/api/passengers/", "file": "backend/src/routes-passengers.ts",
                 "response_fields": ["id", "passport"], "request_fields": ["passport"]},
                {"method": "NOPE", "path": "/api/bad", "response_fields": ["x"]},
                {"method": "GET", "path": "/not-api", "response_fields": ["x"]},
            ],
        })
        self.assertEqual(contracts["entities"], [{"name": "Passenger", "fields": ["id", "passport"]}])
        self.assertEqual(len(contracts["endpoints"]), 1)
        endpoint = contracts["endpoints"][0]
        self.assertEqual(endpoint["method"], "GET")
        self.assertEqual(endpoint["path"], "/api/passengers")
        self.assertEqual(endpoint["response_fields"], ["id", "passport"])

    def test_plan_markdown_round_trips_contracts(self):
        contracts = normalize_contracts({
            "entities": [{"name": "Passenger", "fields": ["passport"]}],
            "endpoints": [{"method": "GET", "path": "/api/passengers",
                           "file": "backend/src/routes-passengers.ts",
                           "response_fields": ["passport"], "request_fields": []}],
        })
        plan = Plan("demo", "context", [Section("frontend/src/api.ts", [], "api", ["all"])],
                    contracts=contracts)
        markdown = plan_markdown(plan)
        head, restored = split_plan_contracts(markdown)
        self.assertNotIn("## Contracts", head)
        self.assertEqual(restored, contracts)

    def test_contract_block_scopes_endpoints_to_their_file(self):
        contracts = normalize_contracts({
            "entities": [],
            "endpoints": [
                {"method": "GET", "path": "/api/passengers",
                 "file": "backend/src/routes-passengers.ts", "response_fields": ["passport"]},
                {"method": "GET", "path": "/api/trains",
                 "file": "backend/src/routes-trains.ts", "response_fields": ["train_no"]},
            ],
        })
        passengers = contract_block(contracts, "backend/src/routes-passengers.ts")
        self.assertIn("/api/passengers", passengers)
        self.assertNotIn("/api/trains", passengers)
        self.assertIn("/api/trains", contract_block(contracts, "frontend/src/api.ts"))

    def test_lint_flags_one_dto_with_two_spellings_of_a_field(self):
        with tempfile.TemporaryDirectory() as directory:
            digest = self._digest(Path(directory))
        body = (
            "export interface PassengerRecord {\n"
            "  id: string;\n"
            "  passport_number: string;\n"
            "  passportNumber: string;\n"
            "}\n"
        )
        plan = Plan("demo", "shared", [Section("backend/src/routes-passengers.ts", [], body, ["all"])])
        problems = lint_plan(plan, digest)
        self.assertTrue(any("same field" in problem and "passport_number" in problem
                            for problem in problems))

    def test_write_sections_injects_contract_only_into_wire_owning_files(self):
        import re

        from appgen.planner import write_sections

        with tempfile.TemporaryDirectory() as directory:
            digest = self._digest(Path(directory))
        contracts = normalize_contracts({
            "entities": [{"name": "Passenger", "fields": ["passport"]}],
            "endpoints": [{"method": "GET", "path": "/api/passengers",
                           "file": "backend/src/routes-passengers.ts",
                           "response_fields": ["passport"], "request_fields": []}],
        })
        architecture = {
            "contracts": contracts,
            "files": [
                {"path": "backend/src/routes-passengers.ts", "depends": [], "summary": "", "covers": ["all"]},
                {"path": "frontend/src/api.ts", "depends": [], "summary": "", "covers": ["all"]},
                {"path": "frontend/src/pages/Home.tsx", "depends": [], "summary": "", "covers": ["all"]},
            ],
            "layout_elements": [],
            "pages": [{"route": "/", "file": "frontend/src/pages/Home.tsx", "elements": []}],
        }

        def ask(system, prompt):
            paths = re.findall(r"^- (frontend/src/\S+) \(depends on", prompt, re.M)
            return "\n\n".join(
                f"## File: {path}\nDepends on: -\nCovers: all\n\nBody for {path}." for path in paths
            )

        plan = write_sections(architecture, digest, ask)
        bodies = {section.path: section.body for section in plan.sections}
        self.assertEqual(plan.contracts, contracts)
        self.assertIn("Wire contract", bodies["frontend/src/api.ts"])
        self.assertIn("`passport`", bodies["frontend/src/api.ts"])
        self.assertIn("GET /api/passengers", bodies["backend/src/routes-passengers.ts"])
        self.assertNotIn("Wire contract", bodies["frontend/src/pages/Home.tsx"])


class CatalogLabelDerivationTest(unittest.TestCase):
    YAML = """\
id: ROOT
name: Train search
description:
  text: Search trains.
children:
- id: REQ-1
  name: Results
  description:
    text: Results list fare classes.
  scenarios:
  - id: SCN-1
    name: Results scenario
    steps:
    - id: STEP-1
      Given: |-
        Seed prerequisites: {"G1001_seats": {"business": {"price": 1870, "available": 1},
        "second": {"price": 576, "available": 0}, "standing": {"price": 576, "available": "Enough"}}}
      When: Open results.
      Then: The row offers business-class seat ( ￥1870.0 ), second-class seat ( ￥576.0 ) and
        standing ticket ( ￥576.0 ).
  children: []
"""

    def _digest(self, directory: Path) -> Digest:
        return digest_requirements(_write_requirements(directory, self.YAML))

    def test_priced_seed_keys_pair_with_the_prose_label(self):
        with tempfile.TemporaryDirectory() as directory:
            digest = self._digest(Path(directory))
        self.assertEqual(
            catalog_labels(digest),
            [("business", "business-class seat"),
             ("second", "second-class seat"),
             ("standing", "standing ticket")],
        )

    def test_label_block_names_key_and_visible_label(self):
        with tempfile.TemporaryDirectory() as directory:
            digest = self._digest(Path(directory))
        block = catalog_label_block(digest)
        self.assertIn("`second` renders `second-class seat`", block)

    def test_contracts_keep_labels_and_page_blocks_carry_them(self):
        contracts = normalize_contracts(
            {"labels": [{"key": "second", "label": "second-class seat"}]}
        )
        self.assertEqual(contracts["labels"], [{"key": "second", "label": "second-class seat"}])
        page = contract_block(contracts, "frontend/src/pages/TicketSearch.tsx")
        self.assertIn("second-class seat", page)
        self.assertNotIn("Wire contract", page)

    def test_plan_markdown_round_trips_labels(self):
        contracts = normalize_contracts(
            {"labels": [{"key": "second", "label": "second-class seat"}]}
        )
        plan = Plan("demo", "context",
                    [Section("frontend/src/pages/Home.tsx", [], "body", ["all"])],
                    contracts=contracts)
        _, restored = split_plan_contracts(plan_markdown(plan))
        self.assertEqual(restored, contracts)


class DeclaredRoleReconcileTest(unittest.TestCase):
    """The requirement's `"Name"(role=X)` annotation is the plan's accessibility contract."""

    def _digest(self, roles, req_id="REQ-1"):
        return Digest(title="t", requirements=[Requirement(id=req_id, name="r", text="", roles=roles)])

    def _arch(self, elements, covers=("REQ-1",)):
        return {"pages": [{"route": "/", "name": "Home", "file": "frontend/src/pages/Home.tsx",
                           "elements": [dict(e) for e in elements], "covers": list(covers)}]}

    def _elements(self, architecture):
        return architecture["pages"][0]["elements"]

    def test_status_annotation_replaces_a_misclassified_region(self):
        architecture = self._arch([{"role": "region", "name": "Note archived"}])
        _reconcile_declared_roles(architecture, self._digest([("Note archived", "status")]))
        self.assertEqual(self._elements(architecture), [{"role": "status", "name": "Note archived"}])

    def test_group_annotation_replaces_a_misclassified_region(self):
        # "Economy fare"(role=group) is a group inside its parent region, not the region
        # itself; a distinct element is never needed, only the exact role the test looks up.
        architecture = self._arch([{"role": "region", "name": "Economy fare"}])
        _reconcile_declared_roles(architecture, self._digest([("Economy fare", "group")]))
        self.assertEqual(self._elements(architecture), [{"role": "group", "name": "Economy fare"}])

    def test_selection_annotation_replaces_a_checkbox(self):
        architecture = self._arch([{"role": "checkbox", "name": "White"}])
        _reconcile_declared_roles(architecture, self._digest([("White", "radio")]))
        self.assertEqual(self._elements(architecture), [{"role": "radio", "name": "White"}])

    def test_incompatible_role_never_invents_a_control_on_the_page(self):
        # A nav link named Home and a delivery radio named Home are different elements;
        # only the requirement block may ask for the radio, the page keeps its link.
        architecture = self._arch([{"role": "link", "name": "Home"}])
        _reconcile_declared_roles(architecture, self._digest([("Home", "radio")]))
        self.assertEqual(self._elements(architecture), [{"role": "link", "name": "Home"}])

    def test_declared_container_is_added_around_rendered_contents(self):
        architecture = self._arch([{"role": "heading", "name": "Hummingbird detail t-shirt"}])
        _reconcile_declared_roles(architecture, self._digest([("Hummingbird detail t-shirt", "row")]))
        self.assertEqual(
            self._elements(architecture),
            [{"role": "heading", "name": "Hummingbird detail t-shirt"},
             {"role": "row", "name": "Hummingbird detail t-shirt"}],
        )

    def test_two_roles_for_one_name_keep_both_elements(self):
        architecture = self._arch([{"role": "button", "name": "Add new passengers"}])
        _reconcile_declared_roles(
            architecture,
            self._digest([("Add new passengers", "button"), ("Add new passengers", "dialog")]),
        )
        self.assertEqual(
            self._elements(architecture),
            [{"role": "button", "name": "Add new passengers"},
             {"role": "dialog", "name": "Add new passengers"}],
        )

    def test_requirement_control_block_carries_a_declared_role_missing_from_the_page(self):
        from appgen.planner import requirement_control_block

        digest = Digest(title="t", requirements=[
            Requirement(id="REQ-1", name="Stock", text="", roles=[("Stock", "status")]),
        ])
        block = requirement_control_block(digest, {"REQ-1"})
        self.assertIn('status "Stock"', block)

    def test_requirement_controls_add_the_home_navigation_link(self):
        from appgen.planner import requirement_controls

        controls = requirement_controls(
            Requirement(id="REQ-1", name="Center", text="", steps=["Return Home and activate My 12306."])
        )
        self.assertIn(("link", "Home"), controls)

        controls = requirement_controls(
            Requirement(id="REQ-1", name="List", text="The list stays on screen.", steps=[])
        )
        self.assertNotIn(("link", "Home"), controls)

    def test_requirement_controls_add_a_caption_heading(self):
        from appgen.planner import requirement_controls

        controls = requirement_controls(
            Requirement(
                id="REQ-1",
                name="Stations",
                text="",
                steps=[
                    "Each query shows Top destinations and exactly one Shanghai (上海) button; "
                    "choosing it sets From to canonical Shanghai."
                ],
            )
        )
        self.assertIn(("heading", "Top destinations"), controls)

    def test_write_sections_names_the_home_link_and_persistent_surfaces(self):
        import re

        from appgen.planner import Digest, Requirement, write_sections

        digest = Digest(
            title="t",
            requirements=[
                Requirement(
                    id="REQ-1",
                    name="Search",
                    text="",
                    steps=[
                        "Then: Ticket search remains visible.",
                        "When: Return Home and activate My 12306.",
                    ],
                )
            ],
        )
        architecture = {
            "files": [
                {"path": "frontend/src/components.tsx", "depends": [], "summary": "", "covers": ["REQ-1"]},
                {"path": "frontend/src/pages/Home.tsx", "depends": [], "summary": "", "covers": ["REQ-1"]},
            ],
            "layout_elements": [],
            "pages": [{"route": "/", "file": "frontend/src/pages/Home.tsx", "elements": []}],
        }

        def ask(system, prompt):
            paths = re.findall(r"^- (frontend/src/\S+) \(depends on", prompt, re.M)
            return "\n\n".join(
                f"## File: {path}\nDepends on: -\nCovers: REQ-1\n\nBody for {path}." for path in paths
            )

        plan = write_sections(architecture, digest, ask)
        bodies = {section.path: section.body for section in plan.sections}
        self.assertIn("return to Home by that name", bodies["frontend/src/components.tsx"])
        self.assertIn('region "Ticket search"', bodies["frontend/src/pages/Home.tsx"])

    def test_write_sections_names_a_revealed_toggle_container_as_a_region(self):
        import re

        from appgen.planner import Digest, Requirement, write_sections

        digest = Digest(
            title="t",
            requirements=[
                Requirement(
                    id="REQ-1",
                    name="Fares",
                    text="",
                    steps=[
                        "Show fares reveals Fare options with its Economy fare group and "
                        "Refund and change rules.",
                    ],
                )
            ],
        )
        architecture = {
            "files": [
                {"path": "frontend/src/pages/FlightResults.tsx", "depends": [], "summary": "", "covers": ["REQ-1"]},
            ],
            "layout_elements": [],
            "pages": [{"route": "/flights", "file": "frontend/src/pages/FlightResults.tsx", "elements": []}],
        }

        def ask(system, prompt):
            paths = re.findall(r"^- (frontend/src/\S+) \(depends on", prompt, re.M)
            return "\n\n".join(
                f"## File: {path}\nDepends on: -\nCovers: REQ-1\n\nBody for {path}." for path in paths
            )

        plan = write_sections(architecture, digest, ask)
        bodies = {section.path: section.body for section in plan.sections}
        self.assertIn('region "Fare options"', bodies["frontend/src/pages/FlightResults.tsx"])

    def test_page_not_serving_the_requirement_is_untouched(self):
        architecture = self._arch([{"role": "region", "name": "Note archived"}], covers=("REQ-2",))
        _reconcile_declared_roles(architecture, self._digest([("Note archived", "status")]))
        self.assertEqual(self._elements(architecture), [{"role": "region", "name": "Note archived"}])

    def test_global_navigation_is_hoisted_out_of_page_element_lists(self):
        architecture = self._arch([
            {"role": "navigation", "name": "Sidebar"},
            {"role": "button", "name": "Notes"},
        ])
        _hoist_layout_navigation(architecture)
        self.assertEqual(architecture["layout_elements"], [{"role": "navigation", "name": "Sidebar"}])
        self.assertEqual(self._elements(architecture), [{"role": "button", "name": "Notes"}])

    def test_named_navigation_label_is_declared_even_when_the_architect_mislabels_it(self):
        # "Open CLOTHES then Men through Global navigation" names the landmark; the
        # architect labelled the header "Breadcrumb", so the correct name is added.
        digest = Digest(title="t", requirements=[Requirement(
            id="REQ-1", name="r", text="",
            steps=["When: Open CLOTHES then Men through Global navigation."],
        )])
        architecture = {"pages": [], "layout_elements": [{"role": "navigation", "name": "Breadcrumb"}]}
        _reconcile_named_navigation(architecture, digest)
        self.assertEqual(architecture["layout_elements"], [
            {"role": "navigation", "name": "Breadcrumb"},
            {"role": "navigation", "name": "Global navigation"},
        ])

    def test_named_navigation_label_is_a_noop_when_already_declared(self):
        digest = Digest(title="t", requirements=[Requirement(
            id="REQ-1", name="r", text="",
            steps=["When: Open CLOTHES then Men through Global navigation."],
        )])
        architecture = {"pages": [], "layout_elements": [{"role": "navigation", "name": "Global navigation"}]}
        _reconcile_named_navigation(architecture, digest)
        self.assertEqual(architecture["layout_elements"], [{"role": "navigation", "name": "Global navigation"}])

    def test_named_navigation_link_is_not_a_landmark_name(self):
        # "inspect the Books navigation link" names the link, not the landmark.
        digest = Digest(title="t", requirements=[Requirement(
            id="REQ-1", name="r", text="",
            steps=["When: Open / and inspect the Books navigation link."],
        )])
        self.assertEqual(_named_navigation_labels(digest), set())


class NestedRegionControlTest(unittest.TestCase):
    def _digest(self, text: str) -> Digest:
        return Digest(title="t", requirements=[Requirement(id="REQ-1", name="r", text="", steps=[text])])

    def test_updates_region_to_and_status_nests_the_status(self):
        digest = self._digest(
            'Choosing L in "Size"(role=combobox) and "Black"(role=radio) updates '
            '"Product information"(role=region) to the variant sale price 36, regular price 45, '
            'and "Stock"(role=status) displaying Available stock: 2.'
        )
        self.assertEqual(_nested_region_controls(digest), [("REQ-1", "Product information", "Stock")])

    def test_updates_region_to_and_status_declares_the_note_on_the_region_section(self):
        digest = self._digest(
            'Choosing L updates "Product information"(role=region) to the variant values, '
            'and "Stock"(role=status) displaying Available stock: 2.'
        )
        plan = Plan("t", "shared", [
            Section("frontend/src/pages/Product.tsx", [], 'region "Product information"', covers=["REQ-1"]),
        ])
        declare_nested_region_controls(plan, digest)
        self.assertIn('nests the "Stock" element inside itself', plan.sections[0].body)

    def test_region_without_a_to_and_status_clause_is_untouched(self):
        digest = self._digest(
            '"Product information"(role=region) exposes Sale price and Regular price; '
            'Stock status displays Available stock.'
        )
        self.assertEqual(_nested_region_controls(digest), [])


class NavWrapsControlsTest(unittest.TestCase):
    def test_nav_wrapping_note_is_appended_to_the_layout_section(self):
        digest = Digest(title="t", requirements=[Requirement(
            id="REQ-1", name="r", text="",
            steps=["When: Activate Sign in in Global navigation."],
        )])
        plan = Plan("t", "shared", [
            Section("frontend/src/components.tsx", [], 'renders <nav aria-label="Global navigation">', covers=["REQ-1"]),
        ])
        declare_nav_wraps_controls(plan, digest)
        self.assertIn("wraps every persistent header entry", plan.sections[0].body)

    def test_nav_wrapping_note_is_untouched_without_a_navigation_label(self):
        digest = Digest(title="t", requirements=[Requirement(
            id="REQ-1", name="r", text="", steps=["When: open the page."],
        )])
        plan = Plan("t", "shared", [
            Section("frontend/src/components.tsx", [], "header", covers=["REQ-1"]),
        ])
        declare_nav_wraps_controls(plan, digest)
        self.assertEqual(plan.sections[0].body, "header")


class PlanLintTest(unittest.TestCase):
    def _digest(self):
        with tempfile.TemporaryDirectory() as directory:
            return digest_requirements(_write_requirements(Path(directory), SAMPLE_YAML))

    def test_lint_reports_uncovered_requirement(self):
        digest = self._digest()
        plan = Plan("task", "shared", [Section("frontend/src/App.tsx", [], "App", covers=[])])
        problems = lint_plan(plan, digest)
        self.assertTrue(any("not covered" in p for p in problems))

    def test_lint_reports_missing_ui_copy(self):
        digest = self._digest()
        plan = Plan("task", "shared", [Section("frontend/src/App.tsx", [], "nothing", covers=["all"])])
        problems = lint_plan(plan, digest)
        self.assertTrue(any("All documents" in p for p in problems))

    def test_lint_reports_dependency_cycle(self):
        digest = self._digest()
        plan = Plan("task", "shared", [
            Section("a.ts", ["b.ts"], "a", covers=["all"]),
            Section("b.ts", ["a.ts"], "b", covers=["all"]),
        ])
        problems = lint_plan(plan, digest)
        self.assertTrue(any("cycle" in p for p in problems))

    def test_lint_reports_template_owned_file(self):
        digest = self._digest()
        plan = Plan("task", "shared", [Section("backend/src/server.ts", [], "server", covers=["all"])])
        problems = lint_plan(plan, digest)
        self.assertTrue(any("template-owned" in p for p in problems))

    def test_lint_clean_plan(self):
        digest = self._digest()
        body = 'App renders a link "All documents" and a button "Create document".'
        plan = Plan("task", "shared", [Section("frontend/src/App.tsx", [], body, covers=["all"])])
        self.assertEqual(lint_plan(plan, digest), [])

    def test_lint_flags_a_page_forbidden_from_rendering_a_region_exposed_control(self):
        req = Requirement(
            id="REQ-1.1.1",
            name="List Documents",
            text="The feed exposes Create document.",
            own_text="The feed exposes Create document.",
        )
        digest = Digest("task", [req])
        body = (
            'Render region "feed" with records. Do not render header controls '
            '(`button "Create document"`); the persistent Layout owns them.'
        )
        plan = Plan(
            "task",
            "shared",
            [Section("frontend/src/pages/Home.tsx", [], body, covers=["REQ-1.1.1"])],
        )
        problems = lint_plan(plan, digest)
        self.assertTrue(any("Create document" in p and "exposes" in p for p in problems))

        patch_plan(plan, digest)
        self.assertIn('Region "feed" itself must expose "Create document"', plan.sections[0].body)
        self.assertNotIn("Do not render header controls", plan.sections[0].body)
        self.assertFalse(any("exposes" in p for p in lint_plan(plan, digest)))

        clean = body.replace("Do not render", "Render")
        clean_plan = Plan(
            "task",
            "shared",
            [Section("frontend/src/pages/Home.tsx", [], clean, covers=["REQ-1.1.1"])],
        )
        self.assertFalse(any("Create document" in p for p in lint_plan(clean_plan, digest)))

    def test_lint_flags_a_shortened_navigation_landmark_name(self):
        req = Requirement(
            id="REQ-3.1",
            name="Follow Questions",
            text="Follow Questions in Main navigation.",
            own_text="Follow Questions in Main navigation.",
            steps=["When: Follow Questions in Main navigation."],
        )
        digest = Digest("task", [req])
        body = 'Global navigation: `<nav aria-label="Main">` containing a link "Questions".'
        plan = Plan(
            "task",
            "shared",
            [Section("frontend/src/components.tsx", [], body, covers=["REQ-3.1"])],
        )
        problems = lint_plan(plan, digest)
        self.assertTrue(any("Main navigation" in p for p in problems))

        patch_plan(plan, digest)
        self.assertIn('aria-label="Main navigation"', plan.sections[0].body)
        self.assertEqual(lint_plan(plan, digest), [])

        # Descriptive prose ("a visible sidebar navigation") is not a naming contract.
        prose = Requirement(
            id="REQ-1.1",
            name="Open the workspace",
            text="Opening / shows a visible Sidebar navigation.",
            own_text="Opening / shows a visible Sidebar navigation.",
            steps=["When: Open / and inspect Sidebar."],
        )
        prose_digest = Digest("task", [prose])
        prose_plan = Plan(
            "task",
            "shared",
            [Section("frontend/src/components.tsx", [], body, covers=["REQ-1.1"])],
        )
        self.assertFalse(any("Sidebar" in p for p in lint_plan(prose_plan, prose_digest)))

        clean = body.replace('aria-label="Main"', 'aria-label="Main navigation"')
        clean_plan = Plan(
            "task",
            "shared",
            [Section("frontend/src/components.tsx", [], clean, covers=["REQ-3.1"])],
        )
        self.assertEqual(lint_plan(clean_plan, digest), [])

    def test_a_validation_message_is_not_a_prohibition(self):
        from appgen.planner import _forbids_control

        manifest = (
            '- `/login`: region "Log in"; button "Show password"; '
            'alert "The email is not a valid email address"'
        )
        self.assertFalse(_forbids_control(manifest, "Show password"))
        self.assertTrue(
            _forbids_control('Do not render header controls such as button "Sign up".', "Sign up")
        )

    def test_lint_and_patch_place_a_named_region_control_the_page_forbids(self):
        req = Requirement(
            id="REQ-2.1",
            name="Sign in",
            text=(
                'Clicking "Log in"(role=button) opens "Log in"(role=region) containing "Email", '
                '"Password", Forgot password? and Sign up entry points.'
            ),
            own_text=(
                'Clicking "Log in"(role=button) opens "Log in"(role=region) containing "Email", '
                '"Password", Forgot password? and Sign up entry points.'
            ),
        )
        digest = Digest("task", [req])
        plan = Plan(
            "task",
            "shared",
            [
                Section("frontend/src/components.tsx", [], 'Header: button "Sign up".',
                        covers=["REQ-2.1"]),
                Section(
                    "frontend/src/pages/Login.tsx",
                    [],
                    'Render region "Log in". The persistent Layout owns the header Sign up control; '
                    "this page does not render it.",
                    covers=["REQ-2.1"],
                ),
            ],
        )
        problems = lint_plan(plan, digest)
        self.assertTrue(any('Sign up' in p and 'region "Log in"' in p for p in problems))

        patch_plan(plan, digest)
        login = next(s for s in plan.sections if s.path.endswith("Login.tsx"))
        self.assertIn('Region "Log in" itself must expose "Sign up"', login.body)
        self.assertNotIn("does not render it", login.body)
        self.assertFalse(any('Sign up' in p for p in lint_plan(plan, digest)))

    def test_lint_requires_the_banner_live_region_in_the_layout(self):
        text = (
            'Entering react state in the banner\'s "Search"(role=searchbox) displays real-time '
            '"Search suggestions"(role=region).'
        )
        req = Requirement(id="REQ-6.1", name="Search", text=text, own_text=text)
        digest = Digest("task", [req])
        plan = Plan(
            "task",
            "shared",
            [Section("frontend/src/components.tsx", [], 'Banner searchbox.', covers=["REQ-6.1"])],
        )
        problems = lint_plan(plan, digest)
        self.assertTrue(any("Search suggestions" in p for p in problems))

        patch_plan(plan, digest)
        self.assertIn('aria-label="Search suggestions"', plan.sections[0].body)
        self.assertFalse(any("never renders it" in p for p in lint_plan(plan, digest)))

    def test_patch_plan_drops_a_page_owned_region_from_the_layout(self):
        text = (
            'Entering react state in the banner\'s "Search"(role=searchbox) displays real-time '
            '"Search suggestions"(role=region).'
        )
        req = Requirement(id="REQ-6.1", name="Search", text=text, own_text=text)
        digest = Digest("task", [req])
        layout_body = (
            "Header contract:\n"
            '- Renders `<section aria-label="Search suggestions">` while typing.\n'
            '- On Enter renders `<section aria-label="Search results">` with matching links.\n'
        )
        plan = Plan(
            "task",
            "shared",
            [
                Section("frontend/src/components.tsx", [], layout_body, covers=["REQ-6.1"]),
                Section(
                    "frontend/src/pages/Home.tsx",
                    [],
                    '- Render `<section aria-label="Search suggestions">` while typing.\n'
                    '- Render `<section aria-label="Search results">` on submit.\n'
                    '- `/search`: searchbox "Search"; region "Search suggestions"; '
                    'region "Search results"',
                    covers=["REQ-6.1"],
                ),
            ],
        )
        patch_plan(plan, digest)
        layout = plan.sections[0].body
        self.assertIn('aria-label="Search suggestions"', layout)
        self.assertNotIn('aria-label="Search results"', layout)
        page = plan.sections[1].body
        self.assertIn('aria-label="Search results"', page)
        self.assertNotIn('aria-label="Search suggestions"', page)
        self.assertIn('searchbox "Search"; region "Search results"', page)
        self.assertIn('The persistent banner owns region "Search suggestions"', page)

    def test_patch_plan_scopes_a_natural_identifier_to_its_owner(self):
        text = "A passenger's passport number is unique within the account."
        req = Requirement(id="REQ-4", name="Passengers", text=text, own_text=text)
        digest = Digest("task", [req])
        architecture = {
            "tables": [
                {
                    "name": "Passenger",
                    "columns": [
                        {"name": "id", "type": "INTEGER", "pk": True, "unique": False},
                        {"name": "user_id", "type": "INTEGER", "pk": False, "unique": False},
                        {"name": "passport_number", "type": "TEXT", "pk": False, "unique": True},
                    ],
                }
            ]
        }
        plan = Plan(
            "task",
            "shared",
            [
                Section(
                    "backend/src/schema.sql",
                    [],
                    '`passport_number TEXT NOT NULL UNIQUE`',
                    covers=["REQ-4"],
                )
            ],
        )
        patch_plan(plan, digest, architecture)
        column = architecture["tables"][0]["columns"][2]
        self.assertFalse(column["unique"])
        body = plan.sections[0].body
        self.assertIn('UNIQUE("user_id", "passport_number")', body)
        self.assertNotIn("passport_number TEXT NOT NULL UNIQUE", body)

    def test_patch_plan_writes_a_spelled_limit_as_a_digit(self):
        text = "Password requires a minimum of eight characters."
        req = Requirement(id="REQ-2", name="Signup", text=text, own_text=text)
        digest = Digest("task", [req])
        plan = Plan(
            "task",
            "shared",
            [Section("frontend/src/pages/Signup.tsx", [], text, covers=["REQ-2"])],
        )
        patch_plan(plan, digest)
        self.assertIn("minimum 8 characters", plan.sections[0].body)
        self.assertNotIn("eight characters", plan.sections[0].body)

    def test_patch_plan_declares_a_named_text_field_placeholder(self):
        text = 'textbox "From" and textbox "To" on the search form'
        req = Requirement(id="REQ-2", name="Search", text=text, own_text=text)
        digest = Digest("task", [req])
        plan = Plan(
            "task",
            "shared",
            [Section("frontend/src/pages/Home.tsx", [], text, covers=["REQ-2"])],
        )
        patch_plan(plan, digest)
        body = plan.sections[0].body
        self.assertIn('placeholder="From"', body)
        self.assertIn('placeholder="To"', body)

    def test_patch_plan_keeps_an_existing_placeholder_and_adds_it_once(self):
        text = 'textbox "From" on the search form'
        plan = Plan(
            "task",
            "shared",
            [
                Section(
                    "frontend/src/pages/Home.tsx",
                    [],
                    text + '\n\n- `placeholder="From"` already declared.',
                    covers=["REQ-2"],
                )
            ],
        )
        patch_plan(plan, Digest("task", []))
        self.assertEqual(1, plan.sections[0].body.count('placeholder="From"'))
        patch_plan(plan, Digest("task", []))
        self.assertEqual(1, plan.sections[0].body.count('placeholder="From"'))

    def test_patch_plan_strips_an_added_sentence_period_from_quoted_copy(self):
        text = (
            "An incorrect password shows The email or password does not match any account. "
            "Rejections retain the form."
        )
        req = Requirement(id="REQ-2", name="Sign in", text=text, own_text=text)
        digest = Digest("task", [req])
        plan = Plan(
            "task",
            "shared",
            [
                Section(
                    "frontend/src/pages/Login.tsx",
                    [],
                    'alert "The email or password does not match any account."',
                    covers=["REQ-2"],
                )
            ],
        )
        patch_plan(plan, digest)
        self.assertIn('alert "The email or password does not match any account"', plan.sections[0].body)
        self.assertNotIn("account.\"", plan.sections[0].body)

        quoted_text = 'The form shows "Save failed." after a rejected write.'
        req = Requirement(
            id="REQ-2",
            name="Save",
            text=quoted_text,
            own_text=quoted_text,
            quoted=["Save failed."],
        )
        digest = Digest("task", [req])
        plan = Plan(
            "task",
            "shared",
            [
                Section(
                    "frontend/src/pages/Edit.tsx",
                    [],
                    'alert "Save failed."',
                    covers=["REQ-2"],
                )
            ],
        )
        patch_plan(plan, digest)
        self.assertIn('alert "Save failed."', plan.sections[0].body)

    def test_patch_plan_keeps_a_period_the_requirement_punctuates(self):
        text = (
            "Empty credentials show Please enter your details. even when only one field is "
            "blank; unknown accounts show User not found."
        )
        req = Requirement(id="REQ-1", name="Sign in", text=text, own_text=text)
        digest = Digest("task", [req])
        plan = Plan(
            "task",
            "shared",
            [
                Section(
                    "frontend/src/pages/Login.tsx",
                    [],
                    'alert "Please enter your details."; alert "User not found."',
                    covers=["REQ-1"],
                )
            ],
        )
        patch_plan(plan, digest)
        self.assertIn('alert "Please enter your details."', plan.sections[0].body)
        self.assertIn('alert "User not found."', plan.sections[0].body)

    def test_patch_plan_restores_the_architecture_message_period(self):
        req = Requirement(
            id="REQ-1", name="Sign in", text="Unknown accounts show a message.", own_text=""
        )
        digest = Digest("task", [req])
        plan = Plan(
            "task",
            "shared",
            [
                Section(
                    "backend/src/routes-auth.ts",
                    [],
                    '401 { error: "User not found" }',
                    covers=["REQ-1"],
                )
            ],
        )
        architecture = {
            "api": [
                {
                    "method": "POST",
                    "path": "/api/auth/login",
                    "errors": ["User not found."],
                }
            ]
        }
        patch_plan(plan, digest, architecture)
        self.assertIn('{ error: "User not found." }', plan.sections[0].body)

    def test_lint_flags_a_frontend_consumed_endpoint_no_backend_declares(self):
        text = "The detail view shows revision history."
        req = Requirement(id="REQ-1", name="Detail", text=text, own_text=text)
        digest = Digest("task", [req])
        plan = Plan(
            "task",
            "shared",
            [
                Section(
                    "backend/src/routes.ts",
                    [],
                    "GET /api/questions/:id returns the question.",
                    covers=["REQ-1"],
                ),
                Section(
                    "frontend/src/pages/Detail.tsx",
                    [],
                    "Fetch GET /api/questions/:id/revisions and render Revision history.",
                    covers=["REQ-1"],
                ),
            ],
        )
        problems = lint_plan(plan, digest)
        self.assertTrue(
            any("GET /api/questions/:id/revisions" in p and "no backend section" in p for p in problems)
        )

        patch_plan(plan, digest)
        self.assertIn("GET /api/questions/:id/revisions", plan.sections[0].body)
        self.assertFalse(
            any("GET /api/questions/:id/revisions" in p for p in lint_plan(plan, digest))
        )

    def test_patch_plan_adds_suggestion_title_lookup_when_the_scenario_requires_it(self):
        text = (
            'Entering react state in the banner\'s "Search"(role=searchbox) displays real-time '
            '"Search suggestions"(role=region).'
        )
        step = "Then: Suggestions and Search results expose the React-state title."
        req = Requirement(id="REQ-6.1", name="Search", text=text, own_text=text, steps=[step])
        digest = Digest("task", [req])
        plan = Plan(
            "task",
            "shared",
            [Section("frontend/src/components.tsx", [], "Banner searchbox.", covers=["REQ-6.1"])],
        )
        patch_plan(plan, digest)
        body = plan.sections[0].body
        self.assertIn("matching public question titles", body)

        quiet = Requirement(id="REQ-6.1", name="Search", text=text, own_text=text, steps=[])
        quiet_digest = Digest("task", [quiet])
        quiet_plan = Plan(
            "task",
            "shared",
            [Section("frontend/src/components.tsx", [], "Banner searchbox.", covers=["REQ-6.1"])],
        )
        patch_plan(quiet_plan, quiet_digest)
        self.assertNotIn("matching public question titles", quiet_plan.sections[0].body)

    def test_patch_plan_restates_cookie_identity_when_a_section_mentions_req_session(self):
        digest = Digest("task", [])
        plan = Plan(
            "task",
            "shared",
            [
                Section(
                    "backend/src/auth.ts",
                    [],
                    "Session identity is a signed-in user id stored in the Express session "
                    "(`req.session.userId`); `login` sets it and `currentUser` reads it.",
                ),
                Section("backend/src/routes-auth.ts", [], "Login returns the user."),
            ],
        )
        patch_plan(plan, digest)
        body = plan.sections[0].body
        self.assertIn("mounts no session middleware", body)
        self.assertIn("Set-Cookie", body)
        self.assertEqual(plan.sections[1].body, "Login returns the user.")

        clean = Plan(
            "task",
            "shared",
            [Section("backend/src/auth.ts", [], "Identity is a cookie the server sets.")],
        )
        patch_plan(clean, digest)
        self.assertNotIn("mounts no session middleware", clean.sections[0].body)

    def test_patch_plan_makes_a_default_filtered_list_complete_when_a_page_splits_it(self):
        backend = Section(
            "backend/src/routes-notes.ts",
            [],
            "`GET /api/notes?status=active|archived` — omitted/default `active` returns "
            "`archived=0` notes; `archived` returns `archived=1` notes.",
        )
        page = Section(
            "frontend/src/pages/Home.tsx",
            [],
            "const activeNotes = notes.filter(n => !n.archived);\n"
            "const archivedNotes = notes.filter(n => n.archived);",
        )
        plan = Plan("task", "shared", [backend, page])
        patch_plan(plan, Digest("task", []))
        self.assertIn("omits the filter returns records in both states", backend.body)

        one_sided = Section(
            "frontend/src/pages/Home.tsx",
            [],
            "const activeNotes = notes.filter(n => !n.archived);",
        )
        quiet = Plan(
            "task",
            "shared",
            [
                Section(
                    "backend/src/routes-notes.ts",
                    [],
                    "`GET /api/notes?status=active|archived` — omitted/default `active` "
                    "returns `archived=0` notes; `archived` returns `archived=1` notes.",
                ),
                one_sided,
            ],
        )
        patch_plan(quiet, Digest("task", []))
        self.assertNotIn(
            "omits the filter returns records in both states", quiet.sections[0].body
        )

    def test_verify_plan_returns_file_mapped_diagnostics(self):
        digest = self._digest()
        plan = Plan("task", "shared", [Section("frontend/src/App.tsx", [], "nothing", covers=[])])
        diags = verify_plan(plan, digest)
        self.assertIsInstance(diags, dict)
        self.assertTrue(any(diags.values()))
        for messages in diags.values():
            for message in messages:
                self.assertTrue(message.startswith("plan gate:"))


class PlanDerivationTest(unittest.TestCase):
    def _compiler(self, directory: Path):
        with patch("appgen.compiler.load_dotenv"), patch("appgen.compiler.OpenAI"), \
             patch.dict(os.environ, {"OPENAI_API_KEY": "offline", "OPENAI_BASE_URL": "https://offline.example/v1"}):
            compiler = Compiler.__new__(Compiler)
            compiler.requirement_dir = _write_requirements(directory / "req", SAMPLE_YAML)
            compiler.output = directory / "out"
            compiler.report = {"stages": []}
            return compiler

    def test_derive_plan_builds_a_plan(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            compiler = self._compiler(directory)
            # Mock the model so sketch_architecture returns a minimal architecture and
            # write_sections emits a section that satisfies the digest.
            def fake_ask(system, user, phase="", target="", **kwargs):
                if "architecture" in phase:
                    return json.dumps({
                        "title": "Generic Document Workspace",
                        "tables": [],
                        "seed": "admin",
                        "api": [],
                        "pages": [{"route": "/", "name": "home",
                                   "elements": [{"role": "link", "name": "All documents"},
                                                {"role": "button", "name": "Create document"}]}],
                        "files": [
                            {"path": "frontend/src/App.tsx", "depends": [],
                             "summary": 'renders "All documents" and "Create document"'},
                        ],
                    })
                return ("## File: frontend/src/App.tsx\n"
                        "Depends on: -\n"
                        "Covers: all\n"
                        'App renders "All documents" and "Create document".\n')
            compiler.model = Mock()
            compiler.model.ask.side_effect = fake_ask
            plan = compiler._derive_plan()
            self.assertTrue(any(s.path == "frontend/src/App.tsx" for s in plan.sections))

    def test_compile_always_derives_then_compiles(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            compiler = self._compiler(directory)
            plan = Plan("derived", "shared",
                        [Section("frontend/src/App.tsx", [], "App", covers=["all"])])
            compiler._derive_plan = Mock(return_value=plan)
            compiler._compile_plan = Mock(return_value=0)
            self.assertEqual(compiler.compile(), 0)
            compiler._compile_plan.assert_called_once_with(plan)

    def test_compile_raises_when_derivation_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            compiler = self._compiler(directory)
            compiler._derive_plan = Mock(side_effect=PlanDerivationError("no plan"))
            compiler._compile_plan = Mock()
            with self.assertRaises(PlanDerivationError):
                compiler.compile()
            compiler._compile_plan.assert_not_called()


class TransientErrorRetryTest(unittest.TestCase):
    """The planner must survive transient provider outages (5xx / reset) instead of
    abandoning the whole derivation."""

    def _model(self, failures_then_success=2):
        model = Model.__new__(Model)
        model.name = "deepseek-flash"
        model.client = Mock()
        model.reasoning = "low"
        model.lock = threading.Lock()
        model.usage = {"calls": 0, "attempts": 0, "prompt_tokens": 0, "completion_tokens": 0,
                       "total_tokens": 0, "cached_tokens": 0, "truncated": 0}
        model.requests = []
        model.consecutive_failures = 0
        call_count = {"n": 0}

        class FakeResponse:
            def __init__(self):
                self.usage = Mock(model_dump=Mock(return_value={}))
                self.choices = [Mock(finish_reason="stop", message=Mock(content="ok", strip=Mock(return_value="ok")))]

        def side_effect(**kwargs):
            call_count["n"] += 1
            if call_count["n"] <= failures_then_success:
                from openai import InternalServerError
                raise InternalServerError("502", response=Mock(status_code=502), body=None)
            return FakeResponse()

        model.client.chat.completions.create.side_effect = side_effect
        return model

    def test_is_transient_error_classifies_5xx_and_connection(self):
        from openai import InternalServerError, APIConnectionError, APITimeoutError, RateLimitError, BadRequestError
        resp = Mock()
        resp.request = Mock()
        self.assertTrue(_is_transient_error(InternalServerError("x", response=resp, body=None), 502))
        self.assertTrue(_is_transient_error(InternalServerError("x", response=resp, body=None), None))
        self.assertTrue(_is_transient_error(APIConnectionError(request=Mock()), None))
        self.assertTrue(_is_transient_error(APITimeoutError(request=Mock()), None))
        self.assertTrue(_is_transient_error(RateLimitError("x", response=resp, body=None), 429))
        # A 400 carrying a proxy stream reset is a transport failure, not a rejection.
        self.assertTrue(_is_transient_error(
            BadRequestError("Upstream HTTP 400: stream error: stream ID 749; PROTOCOL_ERROR", response=resp, body=None), 400))
        self.assertTrue(_is_transient_error(
            BadRequestError("model_proxy_error upstream reset", response=resp, body=None), 400))
        # A plain 400 that is not a proxy reset is not transient.
        self.assertFalse(_is_transient_error(BadRequestError("Unsupported parameter thinking", response=resp, body=None), 400))

    def test_ask_retries_transient_errors_then_succeeds(self):
        with patch.dict(os.environ, {"MODEL_CALL_RETRIES": "4", "MODEL_CALL_RETRY_DELAY": "0"}):
            model = self._model(failures_then_success=2)
            with patch("appgen.compiler.time.sleep"):
                out = model.ask("s", "u", phase="plan-architecture", target="plan")
            self.assertEqual(out, "ok")
            # First call failed twice, then succeeded on the third create.
            self.assertGreaterEqual(model.client.chat.completions.create.call_count, 3)

    def test_derive_plan_retries_whole_derivation_on_transient_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            compiler = PlanDerivationTest()._compiler(directory)
            # First attempt: the architecture call throws a transient error; second succeeds.
            calls = {"n": 0}

            def fake_ask(system, user, phase="", target="", **kwargs):
                calls["n"] += 1
                if calls["n"] == 1:
                    from openai import InternalServerError
                    raise InternalServerError("502", response=Mock(status_code=502), body=None)
                if "architecture" in phase:
                    return json.dumps({
                        "title": "Generic Document Workspace", "tables": [], "seed": "admin",
                        "api": [], "pages": [{"route": "/", "name": "home",
                                              "elements": [{"role": "link", "name": "All documents"},
                                                           {"role": "button", "name": "Create document"}]}],
                        "files": [{"path": "frontend/src/App.tsx", "depends": [],
                                   "summary": 'renders "All documents" and "Create document"'}],
                    })
                return ("## File: frontend/src/App.tsx\n"
                        "Depends on: -\n"
                        "Covers: all\n"
                        'App renders "All documents" and "Create document".\n')

            compiler.model = Mock()
            compiler.model.ask.side_effect = fake_ask
            with patch.dict(os.environ, {"PLAN_ATTEMPTS": "3", "PLAN_CACHE": "0"}):
                with patch("appgen.compiler.time.sleep"):
                    plan = compiler._derive_plan()
            self.assertTrue(any(s.path == "frontend/src/App.tsx" for s in plan.sections))
            # More than one model call happened, proving the whole derivation re-ran.
            self.assertGreater(calls["n"], 1)


class SeedPublishedDatesTest(unittest.TestCase):
    def _digest(self) -> Digest:
        text = (
            'Seed prerequisites: {"Shanghai-Beijing": {'
            '"2026-07-21": [{"number": "G1001"}, {"number": "G1002"}], '
            '"2026-07-22": [{"number": "G1001"}, {"number": "G2002"}]}}'
        )
        return Digest(
            "demo",
            [Requirement(id="REQ-1", name="Timetable", text=text, own_text=text)],
        )

    def test_record_reused_on_a_later_date_keeps_both_dates(self):
        facts = seed_preconditions(self._digest())
        self.assertIn("G1001 is published on 2026-07-21, 2026-07-22.", facts)
        self.assertIn("G2002 is published on 2026-07-22.", facts)


class PackageAssertionTest(unittest.TestCase):
    def test_audit_flags_blacklisted_terms(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "agent.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("appgen/planner.py", "# this mentions a pull request and a workbook\n")
            hits = audit(archive)
            self.assertTrue(any("appgen/planner.py" in h for h in hits))

    def test_audit_flags_task_material(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "agent.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("appgen/tasks/github/plan.md", "match: ...\n")
            hits = audit(archive)
            self.assertTrue(any("task-name component" in h for h in hits))

    def test_audit_clean_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "agent.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("main.py", "# entry point\n")
                zf.writestr("appgen/planner.py", "# generic code\n")
                zf.writestr("requirements.txt", "openai\n")
            self.assertEqual(audit(archive), [])

    def test_audit_rejects_files_outside_the_runtime_allowlist(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "agent.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("infrastructure/compiler.py", "# staged compiler\n")
            hits = audit(archive)
            self.assertTrue(any("outside the runtime allowlist" in h for h in hits))


if __name__ == "__main__":
    unittest.main()
