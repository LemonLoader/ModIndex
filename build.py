"""Checks the game files and builds the published index.

    python build.py --check   only check the files (no network)
    python build.py           also ask every source what it has, and write _site/

Needs: pip install -r requirements.txt
"""
import argparse
import datetime
import json
import os
import pathlib
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request

import jsonschema

ROOT = pathlib.Path(__file__).parent
SITE = ROOT / "_site"

errors = []
warnings = []


def fetch(url):
    headers = {"User-Agent": "LemonLoader-ModIndex"}
    if url.startswith("https://api.github.com/") and os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=120) as response:
        return json.load(response)


def no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'"{key}" is there twice')
        result[key] = value
    return result


def load_games():
    schema = json.loads((ROOT / "schema/game.schema.json").read_text("utf-8"))
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER)
    games, owners = {}, {}
    for path in sorted((ROOT / "games").glob("*.json")):
        try:
            game = json.loads(path.read_text("utf-8"), object_pairs_hook=no_duplicates)
        except ValueError as e:
            errors.append(f"{path.name}: {e}")
            continue
        problems = list(validator.iter_errors(game))
        for problem in problems:
            errors.append(f"{path.name}: {problem.json_path}: {problem.message}")
        if problems:
            continue

        game.setdefault("sources", [])
        for package in game["packages"]:
            if package in owners:
                errors.append(f"{path.name}: {package} is already in {owners[package]}")
            owners[package] = path.name
        ids = [s["id"] for s in game["sources"]]
        for source in {i for i in ids if ids.count(i) > 1}:
            errors.append(f'{path.name}: two sources have the ID "{source}"')
        repos = [p["repo"].lower() for p in game.get("plugins", [])]
        for repo in {r for r in repos if repos.count(r) > 1}:
            errors.append(f'{path.name}: the plugin "{repo}" is there twice')
        for mod in referenced(game):
            if mod.split(":", 1)[0] not in ids:
                errors.append(f'{path.name}: "{mod}" is from a source that isn\'t listed')
        games[path.name] = game
    return games


def referenced(game):
    """Every mod ID a game file mentions."""
    for mod, info in game.get("mods", {}).items():
        yield mod
        yield from info.get("dependsOn", [])
        if "replacedBy" in info:
            yield info["replacedBy"]


# The listings match ModListing in MelonLoaderInstaller's Core/Mods/ModModels.cs, whose IModSource.cs does the same as
# these two functions for sources that aren't in the index.

def thunderstore(source):
    listings = []
    include = {c.lower() for c in source.get("includeCategories", [])}
    exclude = {c.lower() for c in source.get("excludeCategories", [])}
    for package in fetch(f"https://thunderstore.io/c/{source['community']}/api/v1/package/"):
        version = next((v for v in package["versions"] if v["is_active"]), None)  # newest first
        if version is None:
            continue
        categories = {c.lower() for c in package["categories"]}
        listings.append({
            "key": package["full_name"],
            "name": package["name"].replace("_", " "),
            "author": package["owner"],
            "description": version["description"],
            "icon": version["icon"],
            "page": package["package_url"],
            "version": version["version_number"],
            "download": version["download_url"],
            "fileName": package["full_name"] + ".zip",
            "size": version["file_size"],
            "downloads": sum(v["downloads"] for v in package["versions"]),
            "updated": version["date_created"],
            "dependencies": [d.rsplit("-", 1)[0] for d in version["dependencies"]],
            "unlisted": bool(package["is_deprecated"] or package["has_nsfw_content"] or categories & exclude
                             or (include and not categories & include)),
        })
    return listings


def github(source):
    repo = source["repo"]
    api = f"https://api.github.com/repos/{repo}"
    if source.get("prerelease"):
        release = next((r for r in fetch(f"{api}/releases?per_page=10") if not r["draft"]), None)
        if release is None:
            raise ValueError(f"{repo} has no releases")
    else:
        release = fetch(f"{api}/releases/latest")
    pattern = re.compile(source.get("asset", r"\.(zip|dll)$"), re.IGNORECASE)
    asset = next((a for a in release["assets"] if pattern.search(a["name"])), None)
    if asset is None:
        raise ValueError(f"the latest release of {repo} has no file matching {pattern.pattern}")
    return [{
        "key": repo,
        "name": source.get("name", repo.split("/")[1]),
        "author": repo.split("/")[0],
        "description": fetch(api)["description"],
        "page": f"https://github.com/{repo}",
        "version": release["tag_name"],
        "download": asset["browser_download_url"],
        "fileName": asset["name"],
        "size": asset["size"],
        "downloads": asset["download_count"],
        "updated": asset["updated_at"],
    }]


SOURCES = {"thunderstore": thunderstore, "github": github}


# The installer looks these two up itself when it needs them, so they're only checked here.

def check_plugin(plugin):
    file = github({"asset": r"\.dll$", **plugin})[0]["fileName"]
    if not file.lower().endswith(".dll"):
        raise ValueError(f"{file} isn't a .dll")


def is_nightly(artifact):
    run = artifact.get("workflow_run")
    return bool(run and artifact["name"].startswith("melon_data") and not artifact["expired"]
                and run["head_repository_id"] == run["repository_id"])


def check_lemon_version(version):
    api = "https://api.github.com/repos/LemonLoader/MelonLoader"
    if version != "nightly" and not version.startswith("nightly:"):
        release = fetch(f"{api}/releases/tags/{urllib.parse.quote(version, safe='')}")
        if not any(a["name"].startswith(("lemon_data", "melon_data")) for a in release["assets"]):
            raise ValueError("the release has no lemon_data or melon_data file")
        return
    branch = version.partition(":")[2]
    if branch.startswith("#") or re.fullmatch("[0-9a-fA-F]{7,40}", branch):
        for page in range(1, 6):
            runs = fetch(f"{api}/actions/runs?per_page=100&page={page}")["workflow_runs"]
            for run in runs:
                if branch in (f"#{run['run_number']}", f"#{run['id']}") or run["head_sha"].startswith(branch.lower()):
                    artifacts = fetch(f"{api}/actions/runs/{run['id']}/artifacts?per_page=100")["artifacts"]
                    if any(is_nightly(a) for a in artifacts):
                        return
            if len(runs) < 100:
                break
        raise ValueError("that nightly doesn't exist, failed to build or has expired")
    for artifact in fetch(f"{api}/actions/artifacts?per_page=100")["artifacts"]:
        if is_nightly(artifact) and branch in ("", artifact["workflow_run"]["head_branch"]):
            return
    raise ValueError("there are no nightly builds for it right now")


def published(name):
    """The current live version of a game file, so a source that is down keeps its last known mods."""
    base = os.environ.get("PUBLISHED_URL")
    if not base:
        return {}
    try:
        return fetch(base.rstrip("/") + "/games/" + urllib.parse.quote(name)).get("cache", {})
    except (OSError, ValueError):
        return {}


def build(games):
    contents = {}  # the same source can be in several games
    for name, game in games.items():
        checks = [(f'plugin "{p["repo"]}"', check_plugin, p) for p in game.get("plugins", [])]
        if "lemonVersion" in game:
            checks.append((f'lemonVersion "{game["lemonVersion"]}"', check_lemon_version, game["lemonVersion"]))
        for what, check, value in checks:
            try:
                check(value)
            except (OSError, ValueError, KeyError) as e:
                warnings.append(f"{name}: {what} failed: {e}")

        previous = None
        cache = game["cache"] = {}
        for source in game["sources"]:
            key = json.dumps({k: v for k, v in source.items() if k != "id"}, sort_keys=True)
            try:
                if key not in contents:
                    contents[key] = {
                        "fetched": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                        "mods": SOURCES[source["type"]](source),
                    }
                cache[source["id"]] = contents[key]
            except (OSError, ValueError, KeyError) as e:
                previous = published(name) if previous is None else previous
                kept = source["id"] in previous
                if kept:
                    cache[source["id"]] = previous[source["id"]]
                warnings.append(f'{name}: source "{source["id"]}" failed{" (keeping what was published)" if kept else ""}: {e}')

        known = {f"{source}:{mod['key']}" for source, content in cache.items() for mod in content["mods"]}
        for mod in sorted(set(referenced(game))):
            # A mod can also be taken down later, which shouldn't stop everything else from being published
            if mod not in known and mod.split(":", 1)[0] in cache:
                warnings.append(f'{name}: "{mod}" doesn\'t exist')

        for source, content in cache.items():
            needed = {d for mod in content["mods"] for d in mod.get("dependencies", [])}
            needed |= {mod.split(":", 1)[1] for mod in referenced(game) if mod.split(":", 1)[0] == source}
            cache[source] = {
                "fetched": content["fetched"],
                "mods": [m for m in content["mods"] if not m.get("unlisted") or m["key"] in needed],
            }

    shutil.rmtree(SITE, ignore_errors=True)
    (SITE / "games").mkdir(parents=True)
    shutil.copytree(ROOT / "schema", SITE / "schema")
    for name, game in games.items():
        write(SITE / "games" / name, game)
        print(f"{name}: {sum(len(c['mods']) for c in game['cache'].values())} mods, "
              f"{(SITE / 'games' / name).stat().st_size // 1024} KB")
    write(SITE / "index.json", {"games": [{"name": g["name"], "packages": g["packages"], "file": f"games/{n}"} for n, g in games.items()]})


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="only check the files")
    parser.add_argument("--strict", action="store_true", help="treat warnings as errors (used on pull requests)")
    args = parser.parse_args()

    games = load_games()
    if not errors and not args.check:
        build(games)

    in_actions = os.environ.get("GITHUB_ACTIONS")
    for level, messages in (("warning", warnings), ("error", errors)):
        for message in messages:
            print(f"::{level}::{message}" if in_actions else f"{level}: {message}")
    if errors or (args.strict and warnings):
        sys.exit(1)
    print(f"{len(games)} game(s) OK")


if __name__ == "__main__":
    main()
