#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyyaml>=6"]
# ///
"""Checks each action here is one Rune takes, before Rune is asked to.

<pack>/<name>.yaml is an action's document, and <pack>/<name>.py the script it
names with `script: { file: <name>.py }`. Needs PyYAML, which uv fetches;
the actions themselves need nothing beyond Python's standard library.

    uv run check.py
"""
import re, sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
PACKS = ["core", "migrations", "kubernetes"]
NAME = re.compile(r"^[a-z0-9][a-z0-9_.-]*(/[a-z0-9][a-z0-9_.-]*)*$")
INPUT = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,63}$")
TOOL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+-]*$")
ENV = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
FIELDS = {"version", "type", "name", "description", "run", "requires", "variables", "inputs", "script", "modules"}
INPUT_FIELDS = {"name", "label", "type", "options", "default", "required", "help"}
MAX_SCRIPT = 64 * 1024


def check(doc_path):
    wrong = []
    say = wrong.append
    docs = list(yaml.safe_load_all(doc_path.read_text()))
    if len(docs) != 1 or not isinstance(docs[0], dict):
        return [f"holds {len(docs)} documents: an action's file holds that action alone"]
    d = docs[0]
    rel = doc_path.relative_to(ROOT)
    if set(d) - FIELDS:
        say(f"fields Rune does not read: {sorted(set(d) - FIELDS)}")
    if d.get("version") != 1 or d.get("type") != "Action":
        say("it says version: 1 and type: Action")
    if d.get("name") != f"{rel.parent}/{rel.stem}" or not NAME.match(str(d.get("name"))):
        say(f"its name is {rel.parent}/{rel.stem}, as its path")
    if not str(d.get("description", "")).strip():
        say("it needs a description")
    if not str(d.get("run", "")).strip():
        say("it says what runs it, such as run: python3")
    for t in d.get("requires") or []:
        if not TOOL.match(str(t)):
            say(f"requires: {t!r} is not a program's name")
    for v in d.get("variables") or []:
        if not ENV.match(str(v)):
            say(f"variables: {v!r} is not a variable's name")
    seen = set()
    for i in d.get("inputs") or []:
        if not isinstance(i, dict) or set(i) - INPUT_FIELDS or not INPUT.match(str(i.get("name", ""))):
            say(f"input {i!r} is not one Rune takes")
            continue
        if i["name"].upper() in seen:
            say(f"two inputs are called {i['name']}")
        seen.add(i["name"].upper())
        if i.get("type", "text") not in ("text", "select", "number", "boolean"):
            say(f"input {i['name']}: type is text, select, number or boolean")
        if i.get("type") == "select" and i.get("default") and i["default"] not in i.get("options", []):
            say(f"input {i['name']}: its default is not one of its options")
        for k in ("default", "label", "help"):
            if k in i and not isinstance(i[k], str):
                say(f"input {i['name']}: {k} is text; quote it")
    script = d.get("script")
    if not (isinstance(script, dict) and list(script) == ["file"]):
        say("script is { file: <name>.py }, the script beside it")
        return wrong
    f = doc_path.parent / script["file"]
    if f.name != script["file"] or f.stem != rel.stem:
        say(f"its script is {rel.stem}.py, beside it")
    if not f.exists():
        say(f"{f.relative_to(ROOT)} is not there")
        return wrong
    files = [f]
    for m in d.get("modules") or []:  # put beside the script, by file name or as
        p = m.get("path") if isinstance(m, dict) else m
        if not isinstance(p, str) or not p:
            say(f"module {m!r} is a path, or {{path, as}}")
            continue
        mf = ((ROOT / p.lstrip("/")) if p.startswith("/") else (doc_path.parent / p)).resolve()
        if ROOT not in mf.parents or not mf.is_file():
            say(f"module {p} is not a file in the repository")
            continue
        files.append(mf)
    for g in files:
        if g.stat().st_size > MAX_SCRIPT:
            say(f"{g.relative_to(ROOT)} is larger than Rune's 64 KB")
        try:
            compile(g.read_text(), str(g), "exec")  # without writing anything
        except SyntaxError as e:
            say(f"{g.relative_to(ROOT)} does not compile: line {e.lineno}: {e.msg}")
    return wrong


def main():
    bad = 0
    for pack in PACKS:
        docs = sorted((ROOT / pack).glob("*.yaml"))
        scripts = {p.stem for p in (ROOT / pack).glob("*.py")}
        for orphan in sorted(scripts - {d.stem for d in docs}):
            print(f"{pack}/{orphan}.py: no {orphan}.yaml names it")
            bad += 1
        for doc in docs:
            for w in check(doc):
                print(f"{doc.relative_to(ROOT)}: {w}")
                bad += 1
    if bad:
        sys.exit(f"{bad} things Rune would not take")
    print("Every action is one Rune takes.")


if __name__ == "__main__":
    main()
