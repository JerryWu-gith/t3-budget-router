#!/usr/bin/env bash
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RULE_SRC="$SKILL_DIR/templates/t3-global-rule.md"
SETTINGS_TPL="$SKILL_DIR/templates/t3-settings.example.json"

WITH_T3_SETTINGS=0
WITH_CODEX_MEDIUM=0
UNINSTALL=0

usage() {
  cat <<'EOF'
Usage: install.sh [OPTIONS]

Install or uninstall budget-router for Codex + Antigravity inside T3 Code.

Options:
  --with-t3-settings   Merge default/fallback models, favorites, and usageAccess
                       into ~/.t3/userdata/settings.json (creates a one-time .bak)
  --with-codex-medium  Change top-level model_reasoning_effort from "high" to
                       "medium" in ~/.codex/config.toml (creates a one-time .bak)
  --all                Enable both --with-t3-settings and --with-codex-medium
  --uninstall          Remove skill symlinks, Antigravity rule file, and fenced
                       blocks from AGENTS.md / GEMINI.md without deleting other rules
  -h, --help           Show this help message and exit
EOF
}

for arg in "$@"; do
  case "$arg" in
    --with-t3-settings) WITH_T3_SETTINGS=1 ;;
    --with-codex-medium) WITH_CODEX_MEDIUM=1 ;;
    --all)
      WITH_T3_SETTINGS=1
      WITH_CODEX_MEDIUM=1
      ;;
    --uninstall) UNINSTALL=1 ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      usage >&2
      exit 2
      ;;
  esac
done

chmod +x "$SKILL_DIR/budget.py"

SKILL_DIR="$SKILL_DIR" \
RULE_SRC="$RULE_SRC" \
SETTINGS_TPL="$SETTINGS_TPL" \
WITH_T3_SETTINGS="$WITH_T3_SETTINGS" \
WITH_CODEX_MEDIUM="$WITH_CODEX_MEDIUM" \
UNINSTALL="$UNINSTALL" \
python3 - <<'PY'
import json
import os
import pathlib
import re
import shutil

BEGIN = "<!-- BEGIN T3-BUDGET-ROUTER -->"
END = "<!-- END T3-BUDGET-ROUTER -->"

home = pathlib.Path.home()
skill_dir = pathlib.Path(os.environ["SKILL_DIR"])
rule_src = pathlib.Path(os.environ["RULE_SRC"])
settings_tpl = pathlib.Path(os.environ["SETTINGS_TPL"])
with_t3 = os.environ["WITH_T3_SETTINGS"] == "1"
with_codex = os.environ["WITH_CODEX_MEDIUM"] == "1"
uninstall = os.environ["UNINSTALL"] == "1"

codex_skill_link = home / ".codex/skills/budget-router"
agy_skill_link = home / ".gemini/config/skills/budget-router"
agy_rule_file = home / ".gemini/config/rules/t3-budget-router.md"
codex_agents_md = home / ".codex/AGENTS.md"
gemini_md = home / ".gemini/GEMINI.md"
t3_settings_path = home / ".t3/userdata/settings.json"
codex_config_path = home / ".codex/config.toml"

rule_text = rule_src.read_text(encoding="utf-8").strip()
fenced_block = f"{BEGIN}\n{rule_text}\n{END}"
block_re = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END), re.DOTALL)


def remove_symlink_or_print(path: pathlib.Path) -> None:
    if path.is_symlink():
        path.unlink()
        print(f"Removed symlink: {path}")


def strip_block(path: pathlib.Path) -> None:
    if not path.exists() or path.is_symlink():
        return
    orig = path.read_text(encoding="utf-8")
    if block_re.search(orig):
        updated = block_re.sub("", orig)
    elif orig.strip() == rule_text:
        updated = ""
    else:
        return
    updated = re.sub(r"\n{3,}", "\n\n", updated).strip()
    if not updated:
        path.unlink()
        print(f"Removed empty rule file: {path}")
    else:
        path.write_text(updated + "\n", encoding="utf-8")
        print(f"Removed budget-router block (kept existing rules): {path}")


def upsert_block(path: pathlib.Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(fenced_block + "\n", encoding="utf-8")
        print(f"Created rule file: {path}")
        return
    orig = path.read_text(encoding="utf-8")
    if block_re.search(orig):
        updated = block_re.sub(fenced_block, orig, count=1)
        if not updated.endswith("\n"):
            updated += "\n"
        path.write_text(updated, encoding="utf-8")
        print(f"Updated budget-router block: {path}")
    elif orig.strip() == rule_text:
        path.write_text(fenced_block + "\n", encoding="utf-8")
        print(f"Migrated rule file to fenced block: {path}")
    elif not orig.strip():
        path.write_text(fenced_block + "\n", encoding="utf-8")
        print(f"Wrote budget-router block: {path}")
    else:
        sep = "\n\n" if not orig.endswith("\n\n") else ""
        if not orig.endswith("\n"):
            sep = "\n\n"
        path.write_text(orig.rstrip("\n") + "\n\n" + fenced_block + "\n", encoding="utf-8")
        print(f"Appended budget-router block (preserved existing rules): {path}")


def symlink_force(target: pathlib.Path, link_path: pathlib.Path) -> None:
    link_path.parent.mkdir(parents=True, exist_ok=True)
    if link_path.is_symlink() or link_path.is_file():
        link_path.unlink()
    elif link_path.is_dir():
        print(f"Skipped non-symlink directory: {link_path}")
        return
    link_path.symlink_to(target)


def role_to_model_selection(role_cfg: dict) -> dict:
    sel = {"instanceId": role_cfg["provider"], "model": role_cfg["model"]}
    opts = role_cfg.get("options") or {}
    if opts:
        sel["options"] = [{"id": k, "value": v} for k, v in opts.items()]
    return sel


def merge_t3_settings() -> None:
    tpl = json.loads(settings_tpl.read_text(encoding="utf-8"))
    roles = json.loads((skill_dir / "models.json").read_text(encoding="utf-8"))["roles"]

    t3_settings_path.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if t3_settings_path.exists():
        bak = t3_settings_path.with_name(t3_settings_path.name + ".pre-budget-router.bak")
        if not bak.exists():
            shutil.copy2(t3_settings_path, bak)
            print(f"Backed up T3 settings: {bak}")
        raw = t3_settings_path.read_text(encoding="utf-8").strip()
        if raw:
            data = json.loads(raw)

    data["defaultModelSelection"] = role_to_model_selection(roles["primary_main"])
    data["fallbackModelSelection"] = role_to_model_selection(roles["fallback_main"])

    seed_favs = [
        {"provider": roles[k]["provider"], "model": roles[k]["model"]}
        for k in ("primary_main", "fallback_main", "deep_reasoning_offload", "fast_scout_offload")
        if k in roles
    ]
    existing_favs = data.get("favorites")
    if not isinstance(existing_favs, list):
        existing_favs = []
    seen = {(f.get("provider"), f.get("model")) for f in existing_favs if isinstance(f, dict)}
    for fav in seed_favs:
        key = (fav["provider"], fav["model"])
        if key not in seen:
            existing_favs.append(fav)
            seen.add(key)
    data["favorites"] = existing_favs

    provs = data.get("providerInstances")
    if not isinstance(provs, dict):
        provs = {}
    for name, cfg in tpl.get("providerInstances", {}).items():
        cur = provs.get(name) if isinstance(provs.get(name), dict) else {}
        cur.update(cfg)
        provs[name] = cur
    data["providerInstances"] = provs

    t3_settings_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Updated T3 settings: {t3_settings_path}")


def set_codex_medium() -> None:
    if not codex_config_path.exists():
        print(f"Skipped missing Codex config: {codex_config_path}")
        return
    orig = codex_config_path.read_text(encoding="utf-8")
    lines = orig.splitlines()
    changed = False
    in_top_level = True
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_top_level = False
        if in_top_level and re.match(r'^model_reasoning_effort\s*=\s*"high"\s*$', stripped):
            lines[i] = re.sub(r'"high"', '"medium"', line, count=1)
            changed = True
            break
    if not changed:
        print("Codex config.toml top-level model_reasoning_effort is not 'high'; left unchanged.")
        return
    bak = codex_config_path.with_name(codex_config_path.name + ".pre-budget-router.bak")
    if not bak.exists():
        shutil.copy2(codex_config_path, bak)
        print(f"Backed up Codex config: {bak}")
    codex_config_path.write_text("\n".join(lines) + ("\n" if orig.endswith("\n") else ""), encoding="utf-8")
    print(f"Updated model_reasoning_effort to 'medium': {codex_config_path}")


if uninstall:
    remove_symlink_or_print(codex_skill_link)
    remove_symlink_or_print(agy_skill_link)
    if agy_rule_file.exists() or agy_rule_file.is_symlink():
        agy_rule_file.unlink()
        print(f"Removed rule file: {agy_rule_file}")
    strip_block(codex_agents_md)
    strip_block(gemini_md)
    print("budget-router uninstalled (your other rules and T3 settings were preserved).")
else:
    symlink_force(skill_dir, codex_skill_link)
    symlink_force(skill_dir, agy_skill_link)
    print(f"Linked skills -> {codex_skill_link}, {agy_skill_link}")

    agy_rule_file.parent.mkdir(parents=True, exist_ok=True)
    agy_rule_file.write_text(rule_text + "\n", encoding="utf-8")
    print(f"Wrote rule file: {agy_rule_file}")

    upsert_block(codex_agents_md)
    upsert_block(gemini_md)

    profiles_root = home / ".t3/userdata/providers/antigravity"
    if profiles_root.is_dir():
        for prof in profiles_root.iterdir():
            if prof.is_dir() and (prof / "config").is_dir():
                symlink_force(home / ".gemini/config/rules", prof / "config/rules")
                symlink_force(gemini_md, prof / "GEMINI.md")
                print(f"Linked Antigravity profile: {prof.name}")

    if with_t3:
        merge_t3_settings()
    if with_codex:
        set_codex_medium()

    print("budget-router installed and linked for Codex + Antigravity (T3 Code).")
PY
