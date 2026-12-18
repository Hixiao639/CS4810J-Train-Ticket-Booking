# Pi ARC-Bench Lite experiments

The new branch is `codex/pi-agent-v1`, based directly on the pi.dev source release
`v1.10.0` at `23b38e60d3506a7fefc2b31db65e680f4d7a8350`.
The adapter is under `integrations/arcbench` in the attached worktree.

The requirements came from ARC-Bench's Lite ZIP. SHA-256
`51f3919407cc4d7f212cac497be206a48f43860930ff093f383a6057e1cb771a`.
The independent Playwright runner checkout is `09d8bda`.
Generation used `deepseek-flash` and one Pi session per task.

| Run | Change | Local evidence |
| --- | --- | --- |
| `v1` | Original Pi tools plus a deployment prompt | Six generated apps under `runs/v1` |
| `browser` | A second prompt verifies the production UI with Chromium | Keep 8/11, BookStack 10/12. The original runs passed 8/11 and 9/12 respectively |
| `browser-contract` | Browser verification checks named roles and destination screens against the requirements | Keep 11/11 and BookStack 12/12. Four tasks were still running at the sign-in handoff |

The platform catalog lists 182 tests. The public Stack Overflow suite collected 27 tests
while the catalog lists 28. Local scores describe the collected public suites. The full
platform score requires a submitted agent and one completed run per task.

The original Pi baseline passed 91 of 181 collected Lite cases. The breakdown was 9/49
for 12306, 9/12 for BookStack, 38/50 for Ctrip, 8/11 for Keep, 2/32 for PrestaShop,
and 25/27 for Stack Overflow. The last numerator comes from its Playwright report.
The early summary excluded that numerator because its collected count differed from
the catalog count.

The browser-contract version passed 14/32 on PrestaShop. The failure logs show that
shared actions were outside the landmark named in the requirements. The browser
checks need to verify where an action is available, alongside its name and role.
The entry-flows experiment is evaluating shared entry interactions on PrestaShop
and 12306.

The final objective is the six-task Web Practice group. Its 515 catalog cases require
443 passes to cross 86%. The public Web requirements archive contains exactly those
six tasks. SHA-256
`26dddd6531eebd2e9f712cd5dddb0bdc051d40438cf148bba3e37d40b5493ea2`.
The first transfer probe uses the browser-contract version on the full Keep and
BookStack requirements.

After five completed Lite tasks the browser-contract run had 99/132 public cases
passing. Ctrip passed 36/50 and Stack Overflow passed 26/27. An acceptance-first
candidate drafts browser checks directly from the requirements before coding and
runs them after implementation. It is being compared on Lite Keep and Ctrip.

The archives contain the TypeScript runtime and dependency lockfile, with no benchmark inputs,
test files, or credentials. The current candidate archive is `pi-agent-browser-contract.zip`.
Its SHA-256 is `d5cc375d3aab521e85b6492ff9151c9af59d8f1cb52e4b9a821236761a346b0c`.

## Latest Lite runs

The interrupted local `shared-first` evaluation was resumed with the same generated applications.
The public suites passed 122 of 181 collected cases: 12306 38/49, BookStack 6/12,
Ctrip 38/50, Keep 11/11, PrestaShop 29/32, and Stack Overflow 0/27. The Stack
Overflow failures include opening Questions from Main navigation and Log in from the banner.

The earlier `landmarks` version passed 144 of 181 collected local cases. Official Lite
submission `pi-v1-landmarks` bundles its original adapter with the Node 22.12-compatible
deployment dependencies from the previously submitted adapter. Six official jobs were
observed running together under this submission.

| Task | Official run |
|---|---|
| 12306 | [451bc2ed4a7b](https://arc-bench.com/runs/451bc2ed4a7b) |
| BookStack | [284e17f7b9b4](https://arc-bench.com/runs/284e17f7b9b4) |
| Ctrip | [fd6b3d4b8db2](https://arc-bench.com/runs/fd6b3d4b8db2) |
| Keep | [068f45bb7c12](https://arc-bench.com/runs/068f45bb7c12) |
| PrestaShop | [228a2ccb328e](https://arc-bench.com/runs/228a2ccb328e) |
| Stack Overflow | [128cce5478df](https://arc-bench.com/runs/128cce5478df) |

The `scenario-index` candidate indexes scenario names and source line numbers from
the supplied requirements and uses that coverage map during implementation and
Chromium review. A smoke check verified every scenario name and pointer against
all 12 downloaded Lite and full Practice requirements. Its six-task local batch passed 134/181 cases: 12306 16/49, BookStack 12/12,
Ctrip 41/50, Keep 11/11, PrestaShop 29/32, and Stack Overflow 25/27. Results are
under `runs/scenario-index`. The candidate archive is
`pi-agent-scenario-index.zip` with SHA-256
`9e92650b09e00d9fe94da4231a7185223daefff41eddc8814d30602e52ee91e9`.

The official landmarks 12306 run exited before evaluation after the model gateway
returned HTTP 400 wrapping an upstream EOF. The scenario-recovery candidate retries
that specific transient failure and asks Pi to check the last action before
resuming. It also prioritizes shared prerequisites in its browser review. The
12306 and Ctrip local probes write to `runs/scenario-recovery`.

The recovery candidate passed 42/49 on local 12306 and 39/50 on Ctrip. All
six official Lite runs were created under the same `pi-v1-scenario-recovery`
snapshot. Its archive SHA-256 is
`3db2a1624504ce552c406f4c49a2a7f476e42473f6d32b7fed023a95139aac98`.

| Task | Official recovery run |
|---|---|
| 12306 | [b35315a9a459](https://arc-bench.com/runs/b35315a9a459) |
| BookStack | [f69f7307750e](https://arc-bench.com/runs/f69f7307750e) |
| Ctrip | [75670fa67440](https://arc-bench.com/runs/75670fa67440) |
| Keep | [619add7d9112](https://arc-bench.com/runs/619add7d9112) |
| PrestaShop | [08c2969c5950](https://arc-bench.com/runs/08c2969c5950) |
| Stack Overflow | [68039339e437](https://arc-bench.com/runs/68039339e437) |

The landmarks submission completed with 107/182 official passes, including
12306 0/49 after the proxy error, BookStack 6/12, Ctrip 35/50, Keep 11/11,
PrestaShop 29/32 and Stack Overflow 26/28.

The complete recovery local batch passed 156/181 collected tests. BookStack
passed 12/12, Keep 11/11, PrestaShop 26/32 and Stack Overflow 26/27, in
addition to the 12306 and Ctrip results above. An isolated diagnostic copy
of Ctrip passed 43/50 after removing the ARIA role override of the Orders
link. This diagnostic is under `runs/diagnose-native-link` and is independent of
the recovery total. The new native-roles candidate checks whether the general
prompt rule reproduces the improvement with a fresh generation.

The recovery snapshot completed on the Lite website with 101/182 passes:
12306 22/49, BookStack 6/12, Ctrip 35/50, Keep 11/11, PrestaShop 8/32, and
Stack Overflow 19/28. Its corresponding local public-suite result above is
from a separate model generation.

The complete native-roles Lite batch passed 126/181 collected tests: 12306
22/49, BookStack 5/12, Ctrip 41/50, Keep 11/11, PrestaShop 21/32, and Stack
Overflow 26/27. In BookStack, Edit, New Page and Cancel were implemented as
links, whereas those workflow actions are exercised as buttons. The
workflow-controls candidate distinguishes navigation links from workflow
commands. The UI-contracts candidate also adds an index of explicit roles
and names for implementation and review. The two variants are tracked in
their own local run directories.

The local Web Practice collection check used the official ARC-Bench
repository at 09d8bda5687f08afb349664c13133814a6b2e6ae because the Web
catalog's test download returned HTTP 404. It collected 514 of the 515
official catalog cases. Only Stack Overflow differed (66 vs. 67). The
per-task counts, suite revision and test-file hashes are under
`runs/practice-collection/suite-collection.json`. This check did not
generate a Practice application or score it.

## Model route for comparable Lite and Practice runs

On December 15 (Asia/Singapore), a direct request to `api.deepseek.com` for
`deepseek-flash` returned HTTP 200 and the alias `deepseek-flash`. DeepSeek's
December 14 release and pricing documentation identify the direct alias as
DeepSeek-V4.1-Flash-1214. A request to the ARC-Bench gateway also returned HTTP
200 with the alias but no underlying revision or fingerprint. An earlier
official run logged a request routed through TaoToken, so the platform's
underlying Flash release is unverified. The Pro comparison was stopped and
excluded. The new `flash1214-lite` batch uses the direct DeepSeek endpoint,
Flash alias and Pi low thinking setting for all six tasks. Later Practice runs
with names containing `gateway` use the ARC-Bench gateway. Each generation
result records its requested thinking level and API host.

## Practice suite compatibility diagnostics

The public repository's tests and the downloadable Web Practice requirements
can specify different scenario starting conditions. Local evaluations retain
the unmodified public test results. The separate diagnostic runs adjust only
the named condition in a temporary copy and record the original and modified
suite hashes.

| Application | Public suite | Diagnostic | Temporary change |
| --- | ---: | ---: | --- |
| Ctrip `practice-v1` | 78/152 | 133/152 | Derive trip dates from the requirement's July 19 benchmark clock |
| 12306 `practice-v1` | 68/142 | 99/142 | Derive railway dates from the requirement's July 21 benchmark clock |
| 12306 `practice-v1` | 68/142 | 110/142 | Align the railway clock and the passenger form's Determine action |
| BookStack `practice-v1` | 16/35 | 23/35 | Use the verified account named in the requirement |
| BookStack `practice-gateway-prerequisites` | 16/35 | 22/35 | Use the same verified account |
| BookStack `practice-v1` | 16/35 | 35/35 | Use the verified account and start shelf creation from the required bootstrap shelf |
| BookStack `practice-gateway-prerequisites` | 16/35 | 34/35 | Use the same account and bootstrap shelf entry |

The Ctrip reports are under `runs/practice-ctrip-clock-diagnostic`. The
account-only reports are under `runs/practice-bookstack-fixture-diagnostic`.
The reports for both BookStack changes are under `runs/practice-bookstack-shelf-diagnostic`.
The 12306 clock report is under `runs/practice-12306-clock-diagnostic`.
Thirty-seven failures there waited on the passenger form's Confirm button.
The requirement uses Determine, which the app displayed. The follow-up
diagnostic uses that label in the shared setup and keeps the same assertions.
Its report is under `runs/practice-12306-passenger-diagnostic`. Some booking
cases reached payment and then failed when the fixture tried to cancel the
order and restore seat availability through the UI.
The official result comes from a complete submission evaluated on ARC-Bench.

## Official Practice calibration

Snapshot `pi-v1-practice-profile` uses the ARC-Bench gateway. Its ZIP
`pi-agent-practice-profile-v1.zip` has SHA-256
`0345e67fb80b0617246c6a482ae7cde34d624fd988738c2925baad38340f10fb`.
All six regular Web Practice tasks started on this snapshot.

| Practice task | Official Tests | Passed, inferred from the displayed rate and catalog count |
| --- | ---: | ---: |
| [12306](https://arc-bench.com/runs/088aa58f12f3) | 49.3% | 70/142 |
| [BookStack](https://arc-bench.com/runs/55321a58addd) | 94.3% | 33/35 |
| [Ctrip](https://arc-bench.com/runs/7af47a6fac76) | 56.6% | 86/152 |
| [Keep](https://arc-bench.com/runs/710af23a6590) | 100.0% | 33/33 |
| [PrestaShop](https://arc-bench.com/runs/eea1d1fb4f08) | 54.7% | 47/86 |
| [Stack Overflow](https://arc-bench.com/runs/04ab27513717) | 88.1% | 59/67 |
| **Practice total** | **63.69%** | **328/515** |

The submission history shows all six tasks as completed. Each published rate
corresponds to a unique integer pass count at the catalog denominator. The
submission card separately displays a Score of 59.29. The [history page](https://arc-bench.com/competitions/arc-bench-web?tab=history)
shows GitHub and Spreadsheet as Competition tasks.

The official logs show that 12306 and Ctrip entered browser review with about
36 seconds remaining. The application launcher reported port 3000 already in use
for 12306 and PrestaShop. These messages establish runtime issues during
calibration. The logs do not quantify the number of failures caused by either issue.

## ARC-Bench gateway Lite validation

Run `gateway-recovery-lite` generated 12306 and Ctrip with DeepSeek Flash at
high and low thinking respectively. Each app entered browser review with
359 seconds remaining. The published Lite suites scored 38/49 on 12306 and
39/50 on Ctrip. PrestaShop passed 23/32, Stack Overflow 9/27, Keep 11/11,
and BookStack 12/12, for 132/181 collected tests. The catalog lists 182.

Three cumulative diagnostics replayed the same 49-test 12306 suite against
isolated copies of the generated app. The fetched test-file SHA-256 records
match the baseline.

| Diagnostic | Passed | Application change |
| --- | ---: | --- |
| `train-identity-diagnostic-lite` | 43/49 | Put the train number and route in separate table columns |
| `unique-controls-diagnostic-lite` | 47/49 | Close inactive pickers and remove duplicate search and save feedback |
| `booking-display-diagnostic-lite` | 49/49 | Preserve spacing in seat details, display the date in the booking timezone, and render the payment lock sentence together |

The Pi review prompt now asks for these checks when applicable. The diagnostic
scores describe edits to a single generated app. Fresh generation with the
updated prompt is tracked under `flow-verification-lite`.
That fresh run passed 27/49. Its personal center linked directly to
passenger and order pages from the parent menu labels. Restoring the
documented child links in `account-menu-diagnostic-lite` raised it to 39/49
with identical test hashes. The scenario index now highlights navigation
paths repeated across Given and When steps. The next 12306 validation uses
that index in both implementation and browser review.

The Ctrip replay in `accessible-results-diagnostic-lite` passed 44/50 cases
with the same published suite and test-file hashes as its 39/50 baseline.
The isolated app copy uses a single flight-search submit action, exposes the
fare options as a named region, and renders the required child-travel and
order-status text separately. The fresh generation comparison for the
earlier shared-prerequisite prompt is tracked under
`shared-prerequisite-review-lite`. That fresh generation passed 37/50 with
the same requirement file, model settings, and published test-file hashes.
Its city selection and child-travel cases improved, while several order flows
could not reach Orders because the generated account menu overrode the
destination's link role. The isolated `native-order-link-diagnostic-lite`
replay restored the native link role and passed 39/50. Some order cases
still failed after navigation succeeded.

PrestaShop passed 23/32 in `gateway-recovery-lite`. An isolated app copy
with named price and total regions, a named cart image, consistent empty-cart
text, and the logo inside global navigation passed 31/32 in
`named-cart-values-diagnostic-lite`. Moving the search form into that same
landmark passed 32/32 in `checkout-navigation-diagnostic-lite`. The
published suite hashes match across all three runs.

The fresh-session review candidate keeps the published requirements and
generated worktree available and passes a short implementation note when
present. A mock provider verified the handoff after successful generation and
after the implementation timer aborts generation. The live Lite comparisons
are under `fresh-browser-review-lite` for Ctrip and
`nested-summary-review-lite` for PrestaShop. The Ctrip gateway reports
2,486 input tokens on the first fresh review response, compared with
92,352 input tokens including cache reads in the one-session baseline.

Stack Overflow passed 9/27 in `gateway-recovery-lite`. The one-change
`question-feed-landmark-diagnostic-lite` replay names the section that
contains the Ask Question action and question list. With identical test
hashes it passed 24/27. The current prompt calls out named content areas
whose requirements do not prescribe an explicit role. Its fresh Lite
generation is tracked under `named-entry-review-lite`.
That fresh generation passed 23/27 with the named feed in the generated
application. The Ctrip fresh-session run passed 37/50. Its order menu still
replaced the Orders link role with `menuitem`. The review now receives the
source locations of such overrides so it can check each against the
requirements and browser accessibility tree.

The first PrestaShop and 12306 fresh-review applications did not start in a
clean evaluator container. The dependency install stalled while requesting
the public Vite metadata. A registry retry reached npm dependency resolution
errors. In isolated copies, locks with identical direct dependency ranges
allowed installation and exposed missing `./styles.css` imports in both
entries. The next diagnostic uses the same locks and a minimal stylesheet,
with application business logic unchanged. Both apps started and scored
18/32 for PrestaShop and 20/49 for 12306. The adapter now reports missing
relative stylesheet imports to the browser review before the build. Fresh
generation for this candidate runs under `build-preflight-review-lite`.

The fixed-draft Ctrip comparison replays the same generated files with and
without six minutes of Pi browser review. The control reproduced 37/50.
Pi changed only the Orders link role and the reviewed copy passed 41/50
with identical collected test hashes. Opening orders, both cancellation
paths, and account-scoped orders changed to passing. All 37 passing control
cases still passed. A second fixed-draft review on 12306 uses the same
review adapter and the repeated navigation-path index.

The PrestaShop fixed-draft review improved 16/32 to 28/32 on the same
downloaded suite. The only application source edited was the navigation
component. Pi hid the navigation sign-in button when the form was open and
left the cart count exposed. Twelve cases moved to passing and no passed
cases regressed.

The 12306 `build-preflight-review-lite` app timed out installing frontend
dependencies. An isolated copy with a matching lock reached Vite and failed
because `src/useStations.js` imported `../api` instead of `./api`.
The preflight now resolves relative frontend module imports as well as
stylesheets. The fixed-draft follow-up uses the same dependency lock and
lets Pi repair the existing app with the updated preflight.
The reviewer corrected the import in the existing app. The updated
candidate under `railway-module-fixed-draft-review` built successfully and
passed 24/49. Twenty failures stopped on the shared My Passengers link in
the personal center menu. A fixed-draft follow-up under
`railway-entry-focused-review` prioritizes the documented passenger and
ticket-order navigation paths.

Both Ctrip and 12306 used the dependency-free starter on fresh Lite
generation. A read-only Ctrip snapshot built and started with the same
deployment commands as the evaluator. Chromium rendered the flight search
form and accessible Origin field without a page error. That smoke check
covered application startup and the search entry point.

## Priority entry review paired Lite results

The same six generated applications were evaluated before and after browser review with matching published suite hashes. Implementation and reviewed scores were 29/49 and 29/49 for 12306, 12/12 and 12/12 for BookStack, 32/50 and 32/50 for Ctrip, 11/11 and 11/11 for Keep, 17/32 and 17/32 for PrestaShop, and 21/27 and 18/27 for Stack Overflow. In total review changed 122/181 to 119/181. The Stack Overflow reviewer recovered one case and regressed four. This batch does not establish a general improvement from review.

## Workflow review paired Lite results

The workflow-review candidate produced 30/50 before review and 33/50 afterward on Ctrip. The reviewer restored the Orders anchor role, recovering three cases without regressions. On PrestaShop it produced 19/32 before review and 24/32 afterward. The reviewer moved price regions around their corresponding values and fixed the login entry, recovering five cases without regressions. The same downloaded test hashes matched within each pair. These are two generated applications, not a six-task total. The Ctrip delivered app contains a backend .data file written during review; the app loads it at startup, so its fixture state and countdown can be affected.

A separate diagnostic on the reviewed PrestaShop app corrected the accessible name of the saved address radio, raising 24/32 to 25/32, then corrected the Delivery and Bank wire radio names, raising 25/32 to 28/32. The reviewed app and both diagnostic copies used the same published test hashes. These were manual diagnostic edits, and a fresh Pi generation is required to establish whether the agent reproduces them. The review prompt now asks Pi to verify named controls and the complete multi-step flow.

## Clean-copy browser review validation

A paired Lite batch validates the reviewer improvements and the isolated review-copy flow. Ctrip implementation passed 24/50 and its reviewed delivery passed 32/50. The reviewer restored account-navigation links and recovered eight cases with no regressions. PrestaShop implementation and reviewed delivery each passed 12/32, with no improvement. The latter is not comparable to the separate workflow-review PrestaShop draft, which passed 19/32 before review and 24/32 afterward. The clean-copy prompt is now in the adapter, but the 12/32 result does not establish the achieved score improvement was preserved in a different generation.

A six-minute review-only Pi session started from the previously scored 24/32 PrestaShop app. It changed the saved address, Delivery and Bank wire radio accessible names. The same 32-case suite then passed 28/32, recovering four cases with no regressions. This confirms the rule against a fixed draft. A separate new-generation run with the expanded form-control review prompt is still needed to establish fresh-generation reproduction.

## PrestaShop five-fix diagnostic

On one fixed Lite draft, four source-grounded fixes raised 28/32 to 32/32: move the Logo link inside Global navigation, phrase the stock alert to satisfy the stock assertion, place Shipping cost in the Shipping Method region, and expose order Total as its named region. Re-evaluating the same final app passed all 32 cases.

A fresh PrestaShop Pi run then scored 13/32 before browser review and 19/32 after review, recovering six cases without regressions. The implementation lacked `aria-label="Addresses"` on the account overview address link. A diagnostic edit to that fresh draft raised the score from 19/32 to 29/32, recovering ten cases with no regressions, including the account-address and downstream checkout cases. The 29/32 score still has three failures: two contain duplicate Popular Products headings, and one cart-row image lacks the exact product name. A re-evaluation reproduced 29/32. The fixed-draft 32/32 result and fresh-generation 29/32 result are separate runs and must remain separate in reporting.
