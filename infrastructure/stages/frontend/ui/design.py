"""Canonical UI/data records and incremental design updates."""

from copy import deepcopy
import re



INSTRUCTIONS = """Design a complete UI and its frontend data for the current requirement.
Use durable route identity for persisted detail/editor pages. If an item name is unique
only inside a parent, include both parent and item identity in the route. Each route
parameter must match, ignoring case and punctuation, exactly one variable used by that
page's own elements (e.g. :itemTitle for item.title, :pageBookName for page.book.name);
the host restores that variable from the URL on reload.
The result is consumed by a component generator: page metadata alone cannot produce
any controls. Design the actual element tree and variables, not just pages or fixtures.
Use requirement scenarios and visual references as evidence; reuse retrieved UI records
where appropriate. This is design only: return no code, tests, triggers or API definitions.

OUTPUT CONTRACT
Return exactly one complete JSON object, with these FIVE SIBLING root keys in this order:
1. bindings: frontend variable definitions.
2. elements: the actual page roots, containers, controls and displayed content.
3. pages: route, root element, image references and display fixture metadata.
4. requirement_ui: element IDs used by the current requirement.
5. step_ui: current scenario step IDs mapped to element IDs.
Write every section in the final JSON content. Mentioning a section in reasoning does
not return it. Do not stop after a page record. Do not nest elements or bindings inside
pages. For a new page, write its root and controls in elements and all variables they
use in bindings. Fixture variables do not create bindings or elements automatically.

RECORD DEFINITIONS
bindings maps VARIABLE NAMES to {dtype, constraints, initial, source}. dtype is a JSON
type name: string, integer, number, boolean, array, object or null. constraints is an
array of descriptions, initial is the application default, and source describes the
origin. Include input, selection, result, loading or error data needed by this UI.

elements maps ELEMENT IDs to {type, parent, mode, data, prop}. A page root has type
"page" and parent=null. Other elements have a parent ELEMENT ID. Use ordinary UI types:
container, form, input, checkbox, select, button, text, heading, link, list, item, image,
alert or table. mode is an array containing user_read and/or user_write, or [].
data is an array of VARIABLE NAMES, not variable objects. prop contains static text,
label, placeholder, input_type, options, style, href, alt or heading level. Optional
prop.visible is a boolean, {var:VARIABLE_NAME, equals:VALUE} or
{var:VARIABLE_NAME, not_equals:VALUE}. An error or result shown only when its message
is present uses not_equals with the empty value: {var:"form.error", not_equals:""}.
Express business behavior through triggers later, not expression strings embedded in props.

LISTS AND TEXT TEMPLATES
To show each record of an array variable, put one element of type item under a list;
the item and its descendants list that array in data. Their text, label and placeholder
props name record fields in braces: {title}, never {item.title}. Outside an item, {name}
is the last segment of a scalar variable in the element's own data ({title} for
book.title). Display tests replace templates from fixtures, so each fixture record must
supply the fields its templates use.

When the requirement says each record appears as a region (or another role) named by
one of its fields, the item element itself carries that role: prop.role="region",
prop.label="{title}". A record keeps that role in every list that shows it, whether
pinned, regular, archived or search results: a test that finds a note by
getByRole("region", { name: title }) on one list finds it the same way after the note
moves to another. Give every item that displays that kind of record the same role and
label.

pages maps PAGE IDs to {name, route, root, images, fixtures}. route is a URL path, root
is an ELEMENT ID, images lists supplied image IDs. fixtures maps display-state names
to variable overrides; include default={} plus representative states within max_fixtures.
Bindings define defaults; fixtures only override them for display tests. Fixture state
must not become an invented production API response. Preserve explicit image.page hints.

requirement_ui is an array of ELEMENT IDs. step_ui maps this requirement's actual step
IDs to arrays of ELEMENT IDs; use [] for a step without UI.

UPDATES AND REUSE
Return complete records for new or changed items. Each supplied record replaces its
previous definition, so preserve unrelated content on shared pages. Unchanged records
can be omitted FROM their maps, but never omit any of the five root keys. Use {} for
an unchanged map, and list reused element IDs in requirement_ui/step_ui. all_pages is
only a page catalogue; retrieved_pages supplies reusable element and variable records.
A requirement without UI returns all five sections with empty maps/lists.

NATIVE INPUT AND SCOPE
The host synchronizes native input/change values for user_write bindings. UI has no
DB obligations or DB field-mapping model. Preserve visible labels in their original
language. Images describe layout and style, not hidden business logic.

ROLE AND NAME
Automated acceptance tests locate elements by role and accessible name, so the role a
record implies is part of the contract. When the requirement names the role, that
wins over every default below: "Notes and Archived buttons" or "Archived"(role=button)
makes those sidebar entries buttons even though they switch views, and "Questions"
(role=link) makes an entry a link. Otherwise the role follows what the element IS, not
what it does when clicked:

- Navigation entries are links. A site navigation, a breadcrumb and any entry that
  identifies a destination keep role "link", including an application page such as
  Books or a book's own entry. Turning them into buttons breaks every test that reaches
  the page through navigation.
- Actions on the current record are buttons: Save, Cancel, Edit, Delete, New Page.
  These operate on what is already on screen rather than naming a destination, and a
  test addresses them by role button.

Give an input the label the requirement text names for it (Name, Description, Tags),
not a qualified variant such as "Book Tags": the qualifier belongs to the surrounding
container, and the label is matched exactly. A placeholder that repeats the label helps
nothing and is not a substitute for it. Design one level-1 heading per page; a card
heading that repeats the page title is level 2 or omitted.

A page has at most ONE navigation container, and it is the site navigation. Mark that
container prop.role = "navigation", with prop.label set to its name when the requirement
names it. A breadcrumb bar is a container, not navigation:
it repeats destinations the site navigation already lists, and a test that filters the
navigation by one of those links then matches two landmarks. Leave breadcrumbs as a
plain container and do not mark them. Likewise give a region that a test addresses by
name prop.role = "region" and copy that name into prop.label; a region's accessible
name comes from that label, not from a heading inside it.

A requirement that writes "Name"(role=ROLE) declares the role and accessible name a test
locates. A capitalised name the requirement gives in prose to a part of the page is the
same contract even without that notation: "Follow Questions in Main navigation" names
the navigation container (prop.role="navigation", prop.label="Main navigation"), and
"Question feed exposes Ask Question" names the area holding the feed
(prop.role="region", prop.label="Question feed"). Comments, Revision history, Shipping
or Product list used as the name of a section are regions with that label. Record every
such name on the container it names, on every page that shows that container, with
the same contents: "Question feed exposes Ask Question" puts an Ask Question control
inside the Question feed region on the home page as well as on the questions list,
because a test reaches the feed from whichever page it lands on after signing in.
A control the requirement names with a container ("Note archived"(role=status) with
"Undo"(role=button), "Log in"(role=region) containing "Email"(role=textbox)) is a
descendant of that container element, not its sibling.
Page landmarks follow the same rule: a requirement that says "the banner offers Log
in" or "in the banner's Search" means the top bar is the banner landmark, so that
container records prop.role="banner" and holds those controls on every page that has a
top bar. The banner is the one container that encloses the whole top bar: the logo,
the search box and the Log in / Sign up / profile actions are all its descendants. Do
not mark only the logo strip as the banner while the actions sit in a sibling container;
a test that looks for Log in inside the banner then finds nothing. Likewise "main" for the main content and "contentinfo" for a footer when the
requirement refers to them. A page has at most one of each. Record a container's declared role in prop.role (region, dialog, status, group,
timer, tabpanel, article, ...) with the declared name in prop.label. These roles take
their accessible name only from the author: a status, dialog or region whose name is not
in prop.label has no name, even when its text says the right words, and
getByRole("status", { name }) finds nothing. A name that changes with state is a
template of the element's own data: a status showing archive.status has
label "{status}", so its name follows the message ("Note archived", then
"Action undone"). Controls keep their element type for the role: button, link, input,
checkbox, select.

A declared state is part of the same contract. Record it on the element as prop.pressed,
prop.expanded, prop.current, prop.selected or prop.checked, either a boolean or
{var: VARIABLE_NAME} for a state that follows the element's own data. A toggle button
whose requirement says pressed=true/false records prop.pressed; the generated element
exposes the matching aria-* attribute in both states.

MESSAGES AND REPEATED VALUES
Write a message the requirement quotes exactly as quoted. A rule it only describes
("a minimum of eight characters") is written plainly with digits and the requirement's
own key words, "Password must be at least 8 characters (minimum 8 characters)": a test
matches the rule's wording, and "eight" written as a word or a paraphrase misses it.
Show each labelled value once on a page. "Asked", "Modified" and "Viewed" each appear
in one element; do not repeat them in a second summary line, since a text locator then
matches two elements.

VISIBILITY AND CLICKABLE VALUES
Hide a control behind a session or permission rule only when the requirement says it is
absent for that state. "The anonymous entry may expose the control", "available" or a
scenario that opens the page without signing in and expects the control mean it is
shown to everyone; the server rejects the action when it needs an account. A hidden
control that a test expects to see is a failure, and an extra visible one is not.
Labels a record carries that name another collection, such as a question's tags or a
product's category, are links (to that tag or category) or buttons, not plain text:
people click them, and tests address them by role.

REACHING A PAGE
Design the control that opens each page, on the page a person uses it from. When a
scenario begins by acting on a page and ends on another page, both pages belong to the
requirement, and the action has to exist on the first one: an editor or a delete
confirmation is opened by a control on the page that shows the record. Do not design a
destination page and assume its route makes it reachable. Record the destination in that
control's prop.destination as the destination page's root ELEMENT ID; the interaction
stage binds a trigger from that record and cannot infer it from a URL.

NAVIGATION AND EMPTINESS
An acceptance test asserts that a named region is visible, and an element with no
content has no box: a list region designed with an empty default fixture must still
occupy layout space, so the page keeps a visible area for it rather than collapsing to
zero height when the collection is empty. The generated page must reserve that space
instead of letting the region disappear. It must also expose the designed label, since
the region is located by its name.

The complete example below demonstrates the final response, not an intermediate page
summary. Replace its IDs, labels and state with the current requirement's evidence.
"""


OUTPUT_TEMPLATE = {"bindings": {}, "elements": {}, "pages": {}, "requirement_ui": [], "step_ui": {}}


class UIResponseError(ValueError):
    """Attach the concrete output layout after a model record cannot be consumed."""
    def __init__(self, error, proposal):
        super().__init__(f"Cannot read UI/data response: {error}")
        self.feedback = {"response_template": OUTPUT_TEMPLATE,
            "missing_sections": [key for key in OUTPUT_TEMPLATE if not isinstance(proposal, dict) or key not in proposal],
            "repair": "Write the missing variable and element records in the FINAL JSON, not just in reasoning. Return bindings and elements FIRST, then pages, requirement_ui and step_ui as five sibling root keys. A new page needs its root and controls, their variable definitions and actual scenario associations. Do not repeat the rejected pages-only answer or merely add empty maps for a new page."}


class UndefinedBindingError(ValueError):
    """Element data and visibility rules must name defined variables; tests read their values."""
    def __init__(self, undefined, bindings):
        super().__init__(f"Elements reference undefined bindings: {undefined}")
        self.feedback = {"undefined_references": undefined, "defined_bindings": sorted(bindings),
            "repair": "Every element data entry and prop.visible.var must be an exact key of bindings, "
                "either already defined or defined in this response. Add the missing binding records "
                "or use an existing name. A dotted name such as a.b is one whole variable name, not a "
                "path into an object binding a."}


def undefined_bindings(design: dict) -> dict:
    """Map element IDs to the variable names they use that have no binding record."""
    undefined = {}
    for uid, node in design["elements"].items():
        names = list(node.get("data", []))
        rule = node.get("prop", {}).get("visible")
        if isinstance(rule, dict):
            names.append(rule.get("var"))
        missing = [name for name in names if name not in design["bindings"]]
        if missing:
            undefined[uid] = missing
    return undefined


EMPTY_VALUES = ("", None, [], {})


class VisibilityRuleError(ValueError):
    """Display tests evaluate prop.visible; reject rules they cannot read or that hide an element's own content."""
    def __init__(self, issues):
        super().__init__(f"Invalid visibility rules: {issues}")
        self.feedback = {"visibility_rules": issues,
            "repair": "prop.visible is true, false, {var, equals: VALUE} or {var, not_equals: VALUE}, with "
                "exactly one of equals or not_equals. An element that displays a variable must not be shown "
                "only when that variable is empty: an error alert for form.error uses "
                "{var: \"form.error\", not_equals: \"\"}, so it is hidden by default and shown when a "
                "message is set."}


def visibility_issues(design: dict) -> dict:
    """Map element IDs to malformed rules or rules that show the element only when its own data is empty."""
    issues = {}
    for uid, node in design["elements"].items():
        rule = node.get("prop", {}).get("visible", True)
        if isinstance(rule, bool):
            continue
        if not isinstance(rule, dict) or not isinstance(rule.get("var"), str) or \
                len({"equals", "not_equals"} & set(rule)) != 1:
            issues[uid] = {"rule": rule, "problem": "malformed"}
        elif "equals" in rule and rule["var"] in node.get("data", []) and rule["equals"] in EMPTY_VALUES:
            issues[uid] = {"rule": rule, "problem": f"shown only when its own data {rule['var']} is empty"}
    return issues


class RouteBindingError(ValueError):
    """The runtime restores route identity only into a uniquely named variable of that page."""
    def __init__(self, issues):
        super().__init__(f"Route parameters without a unique page variable: {issues}")
        self.feedback = {"route_parameters": issues,
            "repair": "Name each route parameter after the variable that holds that identity on the same "
                "page, ignoring case and punctuation: :pageBookName for page.book.name, :itemTitle for "
                "item.title. Exactly one variable used by the page's elements may match. On reload the "
                "host writes the URL value into that variable; a parameter matching only another page's "
                "variable leaves this page with its default sample."}


class DisplayTestError(ValueError):
    """Step 10 freezes display tests rendered from the design; reject designs it cannot render."""
    def __init__(self, issues):
        super().__init__(f"Display tests cannot be generated for pages: {issues}")
        self.feedback = {"unrenderable_pages": issues,
            "repair": "Fix each listed page. An item element repeats over at most one array variable on "
                "its own data, and an item may not sit inside another repeating item; flatten nested lists "
                "into one array of item records, or show the inner list on its own page or in a non-item "
                "element. A {name} in text, label or placeholder is replaced from fixture values: inside an "
                "item it is a field of the current record ({title}, never {item.title}); elsewhere it is the "
                "last segment of a scalar variable in the element's own data. To show each record of an "
                "array, put an item element under the list and template its children with field names."}


# Roles whose accessible name never comes from their content (WAI-ARIA "name from
# author"). A test that locates one by name needs the name in prop.label. navigation is
# left out: a page has one, and tests reach it without a name as often as with one.
AUTHOR_NAMED_ROLES = {"region", "dialog", "alertdialog", "status", "group", "radiogroup", "timer",
    "tabpanel", "article", "form", "log", "toolbar", "search", "table", "tablist", "listbox", "menu"}
STATE_PROPS = {"pressed": "aria-pressed", "expanded": "aria-expanded", "current": "aria-current",
    "selected": "aria-selected", "checked": "aria-checked"}


class LandmarkError(ValueError):
    """Accessible roles are part of the contract a test sees; duplicates break strict locators."""
    def __init__(self, issues):
        super().__init__(f"Ambiguous page landmarks or headings: {issues}")
        self.feedback = {"landmark_issues": issues,
            "repair": "A page needs one heading per text and level, and at most one container with "
                "prop.role=\"navigation\". A second level-1 heading with the same text makes a role-and-name "
                "locator match two elements. A breadcrumb repeats the site navigation's destinations, so "
                "marking it as navigation gives the page two navigation landmarks that both contain the "
                "same link; leave breadcrumbs unmarked, as plain containers. An element listed under "
                "unnamed_roles has a role whose accessible name comes only from prop.label: add the name "
                "the requirement declares, or a template of the element's own data such as \"{status}\" "
                "when the name follows a changing message. repeated_landmarks lists a banner, main or "
                "contentinfo role used twice on one page; keep it on the one outer container."}


def landmark_issues(design: dict) -> dict:
    """Report pages whose landmarks a role-and-name locator cannot disambiguate.

    Two shapes break a locator on the rendered page.

    A page has one document title. When two level-1 headings carry the same template,
    the page exposes two elements with the same role and name, so a strict locator on
    either one matches both and every assertion on it fails. Lower levels are not
    counted: repeated section headings do not share the document's identity.

    A page also has one site navigation. A breadcrumb repeats the destinations that
    navigation already lists, so if both are marked as navigation, a locator that
    filters the navigation by a shared link matches two landmarks and the click fails.
    The design records the choice in prop.role, so the generator can render only the
    marked container as a landmark.

    Finally, a role such as status, dialog or region takes its accessible name only
    from the author. Designed without prop.label it renders unnamed, and a test that
    locates it by role and name finds nothing however its text reads: a Keep Lite run
    lost three of eleven official tests to an unnamed "Note archived" status.
    """
    issues = {}
    for pid in design["pages"]:
        counts = {}
        marked = []
        unnamed = []
        singles = {}
        for uid, node in page_elements(design, pid).items():
            prop = node.get("prop", {})
            if node.get("type") == "heading" and prop.get("level") == 1:
                name = prop.get("text")
                if isinstance(name, str):
                    counts[name] = counts.get(name, 0) + 1
            if prop.get("role") == "navigation":
                marked.append(uid)
            if prop.get("role") in ("banner", "main", "contentinfo"):
                singles.setdefault(prop["role"], []).append(uid)
            if prop.get("role") in AUTHOR_NAMED_ROLES and not (isinstance(prop.get("label"), str) and prop["label"].strip()):
                unnamed.append(uid)
        duplicated = [name for name, count in counts.items() if count > 1]
        problem = {}
        if duplicated:
            problem["duplicate_level_1_headings"] = duplicated
        if len(marked) > 1:
            problem["navigation_containers"] = marked
        if unnamed:
            problem["unnamed_roles"] = unnamed
        repeated = {role: uids for role, uids in singles.items() if len(uids) > 1}
        if repeated:
            problem["repeated_landmarks"] = repeated
        if problem:
            issues[pid] = problem
    return issues


def binding_key(name: str) -> str:
    """Route parameters and variables match on letters and digits only; the runtime uses the same rule."""
    return re.sub(r"[^a-zA-Z0-9]", "", name).lower()


def route_parameters(route: str) -> list[str]:
    return re.findall(r"(?::|\{)([A-Za-z_][A-Za-z0-9_]*)", route)


def page_variables(design: dict, pid: str) -> list[str]:
    """Variables shown or tested by one page, in the scope the runtime uses for its route identity."""
    names = set()
    for node in page_elements(design, pid).values():
        names.update(node.get("data", []))
        rule = node.get("prop", {}).get("visible")
        if isinstance(rule, dict):
            names.add(rule.get("var"))
    return sorted(name for name in names if name in design["bindings"])


def route_binding_issues(design: dict) -> dict:
    issues = {}
    for pid, page in design["pages"].items():
        variables = page_variables(design, pid)
        unmatched = {name: [var for var in variables if binding_key(var) == binding_key(name)]
            for name in route_parameters(page.get("route", ""))}
        unmatched = {name: found for name, found in unmatched.items() if len(found) != 1}
        if unmatched:
            issues[pid] = {"route": page["route"], "parameter_matches": unmatched, "page_variables": variables}
    return issues


def empty_design() -> dict:
    """Keep UI/data and requirement associations in five independent registries."""
    return {"pages": {}, "elements": {}, "bindings": {}, "requirements": {}, "steps": {}}


def page_elements(design: dict, pid: str) -> dict:
    """Return the IDs in one page's UI subtree, including its root."""
    root = design["pages"][pid]["root"]
    selected = {root}
    while True:
        expanded = selected | {uid for uid, node in design["elements"].items() if node.get("parent") in selected}
        if expanded == selected:
            return {uid: deepcopy(node) for uid, node in design["elements"].items() if uid in selected}
        selected = expanded


def page_context(design: dict, pid: str) -> dict:
    """Return one canonical page together with its UI subtree and the data bindings used by that subtree."""
    elements = page_elements(design, pid)
    variables = {var for node in elements.values() for var in node["data"]}
    variables.update(node.get("prop", {})["visible"]["var"] for node in elements.values() if isinstance(node.get("prop", {}).get("visible"), dict))
    return {"id": pid, **deepcopy(design["pages"][pid]), "elements": elements,
        "bindings": {var: deepcopy(design["bindings"][var]) for var in sorted(variables) if var in design["bindings"]}}


def owners(design: dict, pid: str) -> list[str]:
    """Return requirements that directly reference elements on this page."""
    ids = set(page_elements(design, pid))
    return [rid for rid, bound in design["requirements"].items() if ids.intersection(bound)]


def visible(design: dict, uid: str, values: dict) -> bool:
    """Evaluate static, equals and not_equals visibility rules on the element and its ancestors."""
    visited = set()
    while uid is not None and uid not in visited and uid in design["elements"]:
        visited.add(uid)
        node = design["elements"][uid]
        rule = node.get("prop", {}).get("visible", True)
        if rule is False:
            return False
        if isinstance(rule, dict):
            value = values.get(rule.get("var"))
            if ("not_equals" in rule and value == rule["not_equals"]) or \
                    ("not_equals" not in rule and value != rule.get("equals")):
                return False
        uid = node.get("parent")
    return True


FIELD_TYPES = {"input", "select", "checkbox"}


def align_field_placeholders(design: dict) -> list[dict]:
    """Copy a field's placeholder to every same-labelled field that leaves it out.

    Create and edit forms present the same record, and a test that reaches a field by
    its placeholder on one form reaches it the same way on the other. Designs are
    produced one requirement at a time, so the form designed later often drops the
    placeholder the earlier one carried: in three of four BookStack Lite runs the page
    editor had "Page title" as a label but no placeholder, and the published
    "Reopen page editor" test, which looks the field up by placeholder, failed.

    A field qualifies when another field with the same label has a non-empty
    placeholder and this one has none (absent, None or ""). Only the first placeholder
    seen for a label is used, and a label that carries two different non-empty
    placeholders is left alone: that is a deliberate choice, not an omission. Fields
    without a label are skipped, since nothing ties them to a counterpart. Returns what
    changed so the caller can record it.
    """
    seen = {}
    conflicting = set()
    for node in design["elements"].values():
        prop = node.get("prop", {})
        label, placeholder = prop.get("label"), prop.get("placeholder")
        if node.get("type") not in FIELD_TYPES or not isinstance(label, str) or not label:
            continue
        if isinstance(placeholder, str) and placeholder:
            if seen.setdefault(label, placeholder) != placeholder:
                conflicting.add(label)
    # A field labelled with another field's placeholder text is that field on another
    # form: a Lite BookStack editor labelled its body "Write your page content here..."
    # (the create form's placeholder, under label "Page content") with no placeholder,
    # and the reopen test, which finds the body by placeholder, failed.
    hints = {placeholder for placeholder in seen.values()}
    changes = []
    for uid, node in design["elements"].items():
        prop = node.setdefault("prop", {})
        label = prop.get("label")
        if node.get("type") not in FIELD_TYPES or prop.get("placeholder") or label in conflicting:
            continue
        if label in seen:
            prop["placeholder"] = seen[label]
        elif label in hints:
            prop["placeholder"] = label
        else:
            continue
        changes.append({"element": uid, "label": label, "placeholder": prop["placeholder"]})
    return changes


def align_item_roles(design: dict) -> list[dict]:
    """Give every list item that shows the same record field the role another one has.

    A record moves between lists: a note goes from Other notes to Archived. Designs
    are written one requirement at a time, and the list designed later often drops
    the role the first one declared; in a Keep Lite run the archived item rendered as
    a plain list item while the official suite located it as a region named by its
    title, and two of eleven tests failed.

    A labelled item qualifies as a source when its label is one template such as
    "{title}". An item without prop.role receives the source's role and label when one
    of its descendants displays exactly that template. A field labelled by two
    different roles is ambiguous and left alone. Returns what changed.
    """
    sources, conflicting = {}, set()
    for node in design["elements"].values():
        prop = node.get("prop", {})
        label = prop.get("label")
        if node.get("type") == "item" and isinstance(prop.get("role"), str) and isinstance(label, str) \
                and re.fullmatch(r"\{[A-Za-z_]\w*\}", label):
            if sources.setdefault(label, prop["role"]) != prop["role"]:
                conflicting.add(label)
    children = {}
    for uid, node in design["elements"].items():
        children.setdefault(node.get("parent"), []).append(uid)

    def shown(uid):
        texts, pending = set(), list(children.get(uid, []))
        while pending:
            current = pending.pop()
            text = design["elements"][current].get("prop", {}).get("text")
            if isinstance(text, str):
                texts.add(text.strip())
            pending.extend(children.get(current, []))
        return texts

    changes = []
    for uid, node in design["elements"].items():
        prop = node.setdefault("prop", {})
        if node.get("type") != "item" or prop.get("role"):
            continue
        for label in sorted(set(sources) - conflicting):
            if label in shown(uid):
                prop["role"], prop["label"] = sources[label], label
                changes.append({"element": uid, "role": sources[label], "label": label})
                break
    return changes


def disambiguate_navigation_buttons(design: dict) -> list[dict]:
    """Make a navigation button a link when its page has another button with its name.

    A Lite PrestaShop sign-in page had "Sign in" in the global navigation and as the
    form's submit, both buttons; the official helper opens Sign in through the
    navigation (button or link accepted) and then clicks the page's only button named
    Sign in, so 13 of 32 tests stopped on a strict-mode violation. A link with the
    same destination still opens the page from the navigation and leaves one button.

    Only buttons with fixed text and a destination, inside a navigation or banner
    container, change, and only on pages where a button outside those containers has
    the same text. A sidebar "Notes" button with no namesake stays a button.
    """
    elements = design["elements"]

    def ancestors(uid):
        chain, current = [], elements.get(uid, {}).get("parent")
        while current in elements and current not in chain:
            chain.append(current)
            current = elements[current].get("parent")
        return chain

    def in_navigation(uid):
        return any(elements[a].get("prop", {}).get("role") in ("navigation", "banner") for a in ancestors(uid))
    changes = []
    for pid in design["pages"]:
        members = page_elements(design, pid)
        buttons = {uid: node.get("prop", {}).get("text") for uid, node in members.items()
            if node.get("type") == "button" and isinstance(node.get("prop", {}).get("text"), str)}
        outside = {text for uid, text in buttons.items() if not in_navigation(uid)}
        for uid, text in buttons.items():
            prop = elements[uid].get("prop", {})
            if "{" in text or text not in outside or not prop.get("destination") or not in_navigation(uid):
                continue
            elements[uid]["type"] = "link"
            changes.append({"page": pid, "element": uid, "text": text})
    return changes


def align_destinations(design: dict) -> list[dict]:
    """Copy a control's destination to same-text controls that have none.

    A header repeats on every page, and designs written one requirement at a time give
    the home page's Log in a destination while the copies on other pages lose it. A
    test that signs in from the question list then clicks a Log in that goes nowhere.
    Only buttons and links without an href qualify, and a text with two different
    destinations is ambiguous and left alone.
    """
    seen, conflicting = {}, set()
    for node in design["elements"].values():
        prop = node.get("prop", {})
        text, target = prop.get("text"), prop.get("destination")
        if node.get("type") in ("button", "link") and isinstance(text, str) and target:
            if seen.setdefault(text, target) != target:
                conflicting.add(text)
    def ancestors(uid):
        chain, current = [], design["elements"].get(uid, {}).get("parent")
        while current in design["elements"] and current not in chain:
            chain.append(current)
            current = design["elements"][current].get("parent")
        return chain

    changes = []
    for uid, node in design["elements"].items():
        prop = node.setdefault("prop", {})
        text = prop.get("text")
        if node.get("type") not in ("button", "link") or prop.get("destination") or prop.get("href") \
                or text not in seen or text in conflicting:
            continue
        chain = ancestors(uid)
        # A form's Log in submits; it is not the header entry with the same text. A
        # control already on the destination page would only reload it.
        if seen[text] in chain or any(design["elements"][a].get("type") == "form"
                or design["elements"][a].get("prop", {}).get("role") == "dialog" for a in chain):
            continue
        prop["destination"] = seen[text]
        changes.append({"element": uid, "destination": seen[text]})
    return changes


class RegionContentError(ValueError):
    """A named region repeated on two pages must offer the same actions on both."""
    def __init__(self, issues):
        super().__init__(f"Named regions differ between pages: {issues}")
        self.feedback = {"region_differences": issues,
            "repair": "A region with the same name on several pages is the same part of the "
                "application, and a test reaches it from whichever page it lands on. Add each "
                "listed missing control inside that region on the listed page, with the same "
                "text, type and destination, or rename the regions if they really differ."}


def region_content_issues(design: dict, text: str = "") -> dict:
    """Buttons and links that a same-named region has on one page and lacks on another.

    In a Stack Overflow Lite run the questions list had Ask Question inside "Question
    feed" and the home page's "Question feed" did not; tests sign in, land on the home
    page and click Ask Question in the feed, so 13 of 27 failed there. Only controls
    with fixed text are compared; templated ones repeat per record.

    The check is limited to what the requirement states: a region whose name appears in
    `text`, and a control whose text appears in a sentence of `text` that also names
    that region. BookStack's per-page "Actions" containers differ on purpose and the
    requirement never names them.
    """
    sentences = [part for part in re.split(r"(?<=[.;:])\s+|\n", text) if part.strip()]
    regions = {}
    for pid in design["pages"]:
        elements = page_elements(design, pid)
        for uid, node in elements.items():
            prop = node.get("prop", {})
            if prop.get("role") != "region" or not isinstance(prop.get("label"), str) or "{" in prop["label"]:
                continue
            inside, pending = set(), [uid]
            while pending:
                current = pending.pop()
                for child, child_node in elements.items():
                    if child_node.get("parent") == current:
                        pending.append(child)
                        text = child_node.get("prop", {}).get("text")
                        if child_node.get("type") in ("button", "link") and isinstance(text, str) and "{" not in text:
                            inside.add(text)
            regions.setdefault(prop["label"], {})[pid] = inside
    issues = {}
    for label, pages in regions.items():
        union = set().union(*pages.values())
        for pid, inside in pages.items():
            mentioned = {control for control in union if any(label in sentence and control in sentence
                for sentence in sentences)}
            missing = sorted((union - inside) & mentioned)
            if missing and len(pages) > 1:
                issues.setdefault(label, {})[pid] = missing
    return issues


class ContainedControlError(ValueError):
    """A control the requirement places inside a named container sits outside it."""
    def __init__(self, issues):
        super().__init__(f"Controls outside the container the requirement puts them in: {issues}")
        self.feedback = {"controls_outside_container": issues,
            "repair": "The requirement names these controls as part of the container: "
                "'\"Note archived\"(role=status) with \"Undo\"(role=button)' means the Undo "
                "button is a descendant of the status element, and tests look for it inside "
                "that element. Make the container the parent (or an ancestor) of the control "
                "on the listed page, keeping the container's role and name."}


CONTAINED_CONTROL = re.compile(r'"([^"]+)"\(role=([a-z]+)\) (?:with|containing|offering|exposing)'
    r'(?: an?| the)? "([^"]+)"\(role=[a-z]+\)')


def contained_control_issues(design: dict, text: str = "") -> dict:
    """Controls stated as part of a container that the design puts beside it.

    The requirement phrase '"A"(role=R) with "B"(role=S)' (also containing, offering,
    exposing) makes B part of A; official tests chain the locators, as in Keep's
    getByRole('status', {name: 'Note archived'}).getByRole('button', {name: 'Undo'}).
    A Lite Keep design made the status text a sibling of Undo and lost three tests.

    On each page holding both a container with role R (named A, or with a templated
    name that can become A) and an element whose fixed text or label is B, at least
    one such B must descend from such a container. Pages missing either are skipped.
    """
    statements = {(container, role, control) for container, role, control in CONTAINED_CONTROL.findall(text)}
    issues = {}
    for pid in design["pages"]:
        elements = page_elements(design, pid)

        def ancestors(uid):
            seen = []
            while (uid := elements.get(uid, {}).get("parent")) in elements:
                seen.append(uid)
            return seen
        for container, role, control in statements:
            holders = {uid for uid, node in elements.items() if node.get("prop", {}).get("role") == role
                and isinstance(label := node.get("prop", {}).get("label"), str)
                and (label == container or "{" in label)}
            controls = [uid for uid, node in elements.items()
                if control in (node.get("prop", {}).get("text"), node.get("prop", {}).get("label"))]
            if holders and controls and not any(holders & set(ancestors(uid)) for uid in controls):
                issues.setdefault(pid, []).append({"container": container, "role": role,
                    "control": control, "control_elements": controls, "container_elements": sorted(holders)})
    return issues


def requirement_text(tree) -> str:
    """All requirement descriptions and scenario steps, for checks that follow the text."""
    import json as _json
    root = getattr(tree, "root", None)
    return _json.dumps(root, ensure_ascii=False).replace("\\n", "\n") if root else ""


def normalize_design(design, tree):
    """Fill optional display metadata; accept model decisions without design gates."""
    for pid, page in design["pages"].items():
        page.setdefault("name", pid)
        page.setdefault("images", [])
        page.setdefault("fixtures", {"default": {}})
    for node in design["elements"].values():
        node.setdefault("mode", [])
        node.setdefault("data", [])
        node.setdefault("prop", {})
    for kind, expected in (("requirements", tree.requirements), ("steps", tree.steps)):
        for identity in expected:
            design[kind].setdefault(identity, [])
    align_field_placeholders(design)
    align_item_roles(design)
    align_destinations(design)
    disambiguate_navigation_buttons(design)
    return design


def apply_proposal(design, proposal, rid, tree):
    """Replace supplied JSON records without retrieval, immutable-identity or UI-policy gates."""
    updated = deepcopy(design)
    for kind in ("pages", "elements", "bindings"):
        updated[kind].update(deepcopy(proposal[kind]))
    updated["requirements"][rid] = proposal["requirement_ui"]
    updated["steps"].update(deepcopy(proposal["step_ui"]))
    normalize_design(updated, tree)
    undefined = undefined_bindings(updated)
    if undefined:
        raise UndefinedBindingError(undefined, updated["bindings"])
    rules = visibility_issues(updated)
    if rules:
        raise VisibilityRuleError(rules)
    landmarks = landmark_issues(updated)
    if landmarks:
        raise LandmarkError(landmarks)
    issues = route_binding_issues(updated)
    if issues:
        raise RouteBindingError(issues)
    differences = region_content_issues(updated, requirement_text(tree))
    if differences:
        raise RegionContentError(differences)
    outside = contained_control_issues(updated, requirement_text(tree))
    if outside:
        raise ContainedControlError(outside)
    from infrastructure.stages.frontend.ui.testing import existence_suite  # testing imports this module
    unrenderable = {}
    for pid in updated["pages"]:
        try:
            existence_suite(updated, pid)
        except ValueError as error:
            unrenderable[pid] = str(error)
    if unrenderable:
        raise DisplayTestError(unrenderable)
    return updated
