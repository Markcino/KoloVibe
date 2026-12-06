"""Generate the Phase 10 inventories (API, migrations, mobile screens, console) from the code and contracts of record.

Nothing here is hand-counted: re-run it and compare the output with the committed files to see what changed.
    python scripts/phase10_inventory.py            # writes docs/engineering/phase10/inventory/*.md
    python scripts/phase10_inventory.py --check    # exit 1 if the committed files are stale
Needs PyYAML (already a locked dependency).
"""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "engineering" / "phase10" / "inventory"
HTTP = ("get", "post", "put", "patch", "delete")
SERVICES = ("gateway", "identity", "creators", "content", "engagement", "points", "moderation", "audit",
            "business", "finance", "events", "advertising")


def table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines += ["| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |" for row in rows]
    return "\n".join(lines)


def authentication(spec, operation):
    """OpenAPI alternatives are OR; schemes within a requirement are AND."""
    requirements = operation.get("security", spec.get("security", []))
    return " OR ".join(" + ".join(requirement) or "anonymous" for requirement in requirements) or "anonymous"


def api():
    spec = yaml.safe_load((ROOT / "docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml").read_text())
    rows, groups = [], defaultdict(list)
    for path, item in spec["paths"].items():
        for method in HTTP:
            operation = item.get(method)
            if not operation:
                continue
            auth = authentication(spec, operation)
            roles = ", ".join(operation.get("x-required-roles", []))
            row = (method.upper(), path, operation.get("tags", [""])[0], auth,
                   roles, operation.get("x-implementation", "unmarked"), operation.get("operationId", ""),
                   operation.get("x-service-owner", "unmarked"), operation.get("x-capability", ""))
            rows.append(row)
            groups[row[2]].append(row)
    implementation = Counter(row[5] or "unmarked" for row in rows)
    auth_counts = Counter(row[3] for row in rows)
    text = ["# API inventory (generated)", "",
            f"Source: `docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml` (the contract of record; draft status). "
            f"**{len(rows)} contract operations**, including planned operations. "
            f"By `x-implementation` marker: " + ", ".join(f"{k} {v}" for k, v in sorted(implementation.items())) + ".", "",
            "Markers, owners and capabilities below come from the contract; they are not deployment or acceptance evidence. "
            "Authentication uses the operation override or inherited root security. `+` means all schemes are required; "
            "`OR` separates alternatives. Planned operations are not counted as built. "
            "Gateway parity checks are in `scripts/test_gateway_route_contract.py`; Business reconciliation checks "
            "are in `scripts/test_business_contract_reconciliation.py`.", "",
            "## Authentication requirements", "", table(("Requirement", "Operations"), sorted(auth_counts.items())), "",
            "## Operations by tag", "", table(("Tag", "Operations"), [(k, len(v)) for k, v in sorted(groups.items())]), ""]
    for tag, items in sorted(groups.items()):
        text += [f"## {tag}", "", table(("Method", "Path", "Tag", "Auth", "Roles", "Implementation", "operationId",
                                          "Owner", "Capability"), items), ""]
    return "\n".join(text)


def migrations():
    rows, total = [], 0
    for service in SERVICES + ("web (console)",):
        directory = ROOT / ("apps/web_django/web/migrations" if service.startswith("web") else f"services/{service}/service/migrations")
        names = sorted(p.stem for p in directory.glob("0*.py")) if directory.exists() else []
        total += len(names)
        rows.append((service, len(names), ", ".join(n.split("_", 1)[0] + " " + n.split("_", 1)[1] for n in names) or "none (no database)"))
    return "\n".join(["# Database migration inventory (generated)", "",
                      f"{total} migration files across all {len(SERVICES)} application services and the console. "
                      "File presence is not evidence of migration application, database isolation, drift checks or acceptance. "
                      "The PostgreSQL checks include `scripts/test_postgres_foundations.py`, "
                      "`scripts/test_business_postgres.py`, `scripts/test_finance_postgres.py` and "
                      "`scripts/test_events_postgres.py`; consult exact-revision CI and runtime records for results.", "",
                      table(("Service", "Count", "Migrations in order"), rows), ""])


def screens():
    coverage = (ROOT / "docs/mobile-design-coverage.md").read_text()
    designed = {}
    for line in coverage.splitlines():
        match = re.match(r"\|\s*M-(\d{3}) · ([^|]+?)\s*\|.*?\|\s*`([a-z_]+\.json)`\s*\|\s*([^|]*?)\s*\|", line)
        if match:
            designed[int(match.group(1))] = (match.group(2), match.group(3), match.group(4))
    binding, visual, header = {}, {}, ""
    for line in coverage.splitlines():
        if line.startswith("| Screen |"):
            header = line
            continue
        match = re.match(r"\|\s*M-(\d{3}) · [^|]+\|([^|]*)\|([^|]*)\|", line)
        if not match or "node" in line:
            continue
        number, first, second = int(match.group(1)), match.group(2).strip(), match.group(3).strip()
        if header.startswith("| Screen | Mode |"):
            binding[number] = (first, second)  # later tables are newer: they overwrite earlier rows
        elif header.startswith("| Screen | Class |"):
            visual[number] = first
    registries, declared = [], set(designed)
    route_source = (ROOT / "apps/mobile/lib/app/screen_route.dart").read_text()
    # Use registries imported by ScreenRoute, rather than assuming numeric ranges are implemented.
    for relative in re.findall(r"import '../(features/[^']+screens\.dart)';", route_source):
        source = (ROOT / "apps/mobile/lib" / relative).read_text()
        label = relative.split("/")[1].capitalize()
        registry_rows = []
        for name, number in re.findall(r"static const (\w+) = (\d+);", source):
            if name in {"first", "last"} or int(number) in declared:
                continue
            declared.add(int(number))
            registry_rows.append((f"M-{int(number):03d}", name))
        registries.append((label, relative, registry_rows))
    rows = []
    for number in sorted(designed):
        name, group, prd = designed[number]
        mode, endpoint = binding.get(number, ("not in these tables (see FL-D and Phase 4 matrices)", ""))
        rows.append((f"M-{number:03d}", name, group.replace(".json", ""), prd, mode, endpoint, visual.get(number, "")))
    tests = len(list((ROOT / "apps/mobile/test").glob("*_test.dart")))
    files = len(list((ROOT / "apps/mobile/lib").rglob("*.dart")))
    text = [
        "# Mobile screen inventory (generated)", "",
        f"Sources: `docs/mobile-design-coverage.md` ({len(designed)} original designed routes) and the domain registries "
        f"imported by `apps/mobile/lib/app/screen_route.dart`. **{len(declared)} distinct route identifiers recorded**; "
        f"{files} Dart source files; {tests} test files. A route declaration is not evidence of implementation or acceptance: "
        "routes may be aliases, empty/error states or unavailable notices, and domain features remain capability-gated. "
        "Inspect the builders in `apps/mobile/lib/app/routes/` for behavior; do not infer missing numeric routes are built.", "",
        "'Binding mode' and 'Endpoint' are copied from the coverage register's binding tables (latest wins); 'Visual class' "
        "from its 20 November review. They are historical records, not a fresh assessment. This generator does not run "
        "widgets, inspect Figma, or verify device, accessibility or staging acceptance.", "",
        "## Designed screens (M-001 to M-108)", "",
        table(("Route", "Screen", "Design group", "PRD", "Binding mode", "Endpoint / condition", "Visual class (20 Nov)"), rows), "",
    ]
    for label, relative, registry_rows in registries:
        text += [f"## {label} route declarations", "", f"Source: `apps/mobile/lib/{relative}`.", "",
                 table(("Route", "Registry name"), registry_rows), ""]
    return "\n".join(text)


def console():
    urls = (ROOT / "apps/web_django/web/urls.py").read_text()
    rows = []
    for match in re.finditer(r'path\(\s*(f?)"([^"]*)",\s*([\w.]+(?:\.as_view\([^)]*\))?)[^\n]*?(?:name=(f?)"([^"]+)")?', urls):
        rows.append((("/" + match.group(2)).replace("//", "/"), match.group(5) or "", match.group(3)))
    templates = sorted(p.name for p in (ROOT / "apps/web_django/templates").glob("*.html"))
    return "\n".join([
        "# Administrator and moderator dashboard inventory (generated)", "",
        f"Source: `apps/web_django/web/urls.py`. {len(rows)} route declarations (some are generated in loops over a kind), "
        f"{len(templates)} templates. Static declarations are not evidence of implemented journeys, route security, "
        "deployment or acceptance. Loop placeholders below are declarations, not expanded URLs. The console is reserved "
        "for administrators and moderators. Route-security checks are in "
        "`apps/web_django/tests/test_route_security_matrix.py`; consult exact-revision results for authentication, MFA, "
        "object authorization and CSRF evidence.", "",
        table(("Path", "Route name", "View"), rows), "", "## Templates", "", ", ".join(templates), ""])


FILES = {"API_Inventory.md": api, "Migration_Inventory.md": migrations, "Mobile_Screen_Inventory.md": screens,
         "Console_Inventory.md": console}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    arguments = parser.parse_args(argv)
    stale = []
    for name, build in FILES.items():
        text = build()
        path = OUT / name
        if arguments.check:
            if not path.exists() or path.read_text() != text:
                stale.append(name)
        else:
            OUT.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            print("wrote", path.relative_to(ROOT))
    if stale:
        print("stale:", ", ".join(stale))
        return 1
    return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
