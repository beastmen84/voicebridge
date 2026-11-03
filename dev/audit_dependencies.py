"""Check installed package versions against PyPI's published vulnerability data."""

import argparse
import importlib.metadata
import json
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path


def check_package(package: tuple[str, str]) -> dict:
    name, version = package
    # CUDA builds use a local version suffix absent from PyPI's advisory index.
    public_version = version.split("+", 1)[0]
    url = f"https://pypi.org/pypi/{urllib.parse.quote(name, safe='')}/{public_version}/json"
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "VoiceBridge-dependency-audit"})
        with urllib.request.urlopen(request, timeout=30) as response:
            metadata = json.load(response)
    except (OSError, ValueError, urllib.error.HTTPError) as exc:
        return {"name": name, "version": version, "source": url, "error": str(exc)}
    advisories = []
    seen = set()
    for advisory in sorted(metadata.get("vulnerabilities", []), key=lambda item: not item["id"].startswith("GHSA")):
        aliases = {advisory["id"], *advisory.get("aliases", [])}
        if advisory.get("withdrawn") or aliases & seen:
            continue
        seen.update(aliases)
        advisories.append({
            "id": advisory["id"], "aliases": advisory.get("aliases", []),
            "fixed_in": advisory.get("fixed_in", []), "url": advisory.get("link"),
        })
    return {"name": name, "version": version, "source": url, "advisories": advisories}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-packages", type=Path, help="Inspect a separate runtime without executing its packages")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    distributions = (
        importlib.metadata.distributions(path=[str(args.site_packages)])
        if args.site_packages else importlib.metadata.distributions()
    )
    packages = sorted({(item.metadata["Name"], item.version) for item in distributions if item.metadata["Name"]})
    with ThreadPoolExecutor(max_workers=12) as executor:
        results = list(executor.map(check_package, packages))
    affected = [item for item in results if item.get("advisories")]
    errors = [item for item in results if item.get("error")]
    report = {
        "checked_at": datetime.now(UTC).isoformat(),
        "scope": "PyPI package advisories; presence does not prove application reachability; native libraries excluded",
        "package_count": len(results), "affected_packages": len(affected), "query_errors": len(errors),
        "packages": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Checked {len(results)} packages; affected: {len(affected)}; query errors: {len(errors)}")
    for item in affected:
        print(f"ADVISORIES: {item['name']} {item['version']} ({len(item['advisories'])})")
    for item in errors:
        print(f"ERROR: {item['name']} {item['version']}: {item['error']}")
    return 2 if errors else int(bool(affected))


if __name__ == "__main__":
    raise SystemExit(main())
