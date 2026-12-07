"""Inventory Node-AI trial dependencies without importing archived modules or reading credentials."""
import argparse
import ast
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys

DECISIONS = {
    "miner_retriever": ("Football-AI retrieval", "trial", "Fresh bilingual questions with reopened evidence and stage telemetry"),
    "structural_embedding_miner": ("Football-AI retrieval", "trial", "Paired structural-vector ablation"),
    "perceptual_kg_reasoner": ("NLKE explorer", "deferred", "Timed reviewer navigation tasks with independently verified endpoints"),
    "markov_predictor": ("operator navigation", "deferred", "Later sessions with explicit selection events and a popularity baseline"),
    "node_ai_repl": ("operator commands", "reference", "A single missing operator task with an offline destination test"),
    "wikipedia_football_parser": ("wiki-source football adapter", "trial", "Additional supported fields across three languages"),
    "workflow_analyzer": ("optimization log", "trial", "Compare estimated with measured qualification and research timings"),
    "codex_db_evaluate": ("pack-verify", "trial", "Blind keys, critical errors and abstention controls"),
    "codex_db_performance_gate": ("pack-verify", "trial", "Faster but incorrect replay fails"),
    "codex_db_build": ("pack-verify", "trial", "Reproduce frozen digest and demonstrate independent non-football build"),
    "codex_source_contract": ("wiki-source", "trial", "Pinned provenance, rights and cross-domain coverage"),
    "codex_source_build": ("pack-verify", "trial", "Missing and conflicting origins surface in the coverage receipt"),
    "codex_help_contract": ("wiki-source", "trial", "Reopen exact source bytes after a dated correction"),
    "codex_help_drift": ("pack-verify", "trial", "Added, changed and removed passages produce distinct review outcomes"),
    "parity": ("pack-verify", "trial", "Corrupt a directed relation and a source revision"),
    "fixture_builder": ("pack-verify", "trial", "Stable fixtures and idempotent replay")
}
for name in ("codex_help_capture","codex_help_parse","codex_runtime_capture","codex_source_fetch","codex_source_record"):
    DECISIONS[name] = ("Node-AI operator tooling","retain with owner","Reproduce capture and validate the recorded source revision")


def inventory(root):
    files = sorted(p for folder in ("tools","flags") for p in (root/folder).rglob("*.py")
                   if not any(t.startswith(".") or t in ("build","__pycache__","dist") for t in p.relative_to(root).parts))
    files.append(root/"node_ai_repl.py")
    modules = {p.relative_to(root).with_suffix("").as_posix().replace("/","."):p for p in files}
    callers = defaultdict(set)
    entries = []
    for mod, path in modules.items():
        raw = path.read_bytes()
        rel = path.relative_to(root).as_posix()
        tree = ast.parse(raw, filename=rel)
        imports = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                imports.update(a.name for a in n.names)
            elif isinstance(n, ast.ImportFrom):
                parent = mod.split(".")[:-n.level] if n.level else []
                prefix = ".".join([*parent,n.module or ""]).strip(".")
                if prefix:
                    imports.add(prefix)
                imports.update((prefix+"."+a.name).strip(".") for a in n.names)
        for target in imports:
            if target in modules:
                callers[target].add(rel)
        top = {i.split(".")[0] for i in imports}
        role = "test" if path.name.startswith("test_") or "tests" in path.parts else "module"
        owner, decision, gate = DECISIONS.get(path.stem, ("Node-AI","retain with owner","Open a trial when a destination failure is identified"))
        if role=="test" or path.stem=="__init__":
            owner,decision,gate="Node-AI","supporting file","Run with the owning module"
        entries.append(dict(module=mod,path=rel,sha256=hashlib.sha256(raw).hexdigest(),role=role,
                            imports=sorted(imports),external_or_unresolved=sorted(t for t in top if t not in sys.stdlib_module_names and not (root/t).exists() and not (root/(t+".py")).exists()),
                            model_mentions=[i for i,line in enumerate(raw.decode("utf-8-sig").splitlines(),1) if "haiku" in line.lower() or "anthropic" in line.lower()],
                            destination=owner,decision=decision,acceptance=gate))
    for entry in entries:
        entry["static_callers_in_inventory"] = sorted(callers[entry["module"]])
    return entries


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("node_ai",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    rows=inventory(a.node_ai.resolve())
    a.output.write_text(json.dumps(rows,indent=2)+"\n",encoding="utf8")
    print(len(rows),"paths")
