"""Audit a batch without allowing new assignments to rewrite published identities."""
from collections import defaultdict

from .naming import canonical_key as key, same_node


def partition(additions, published, boundaries, registry, audit):
    aliases = {key(b["name"]): key(b["target"]) for b in boundaries}
    owners = defaultdict(set)
    for r in published:
        owners[key(r["standard"])].add(key(r["parent"]))
    for k, entry in registry.items():
        owners[k].add(key(entry["parent"]))

    # Reserve parent names first. Two conflicting new assignments must not be
    # resolved by iteration order, and a proposed parent cannot steal a term.
    blocked_roots = {p for p in aliases if owners[p] and owners[p] != {aliases[p]}}
    for name, target in aliases.items():
        if name not in blocked_roots:
            owners[name].add(target)
    proposed = defaultdict(set)
    candidates = []
    for row in additions:
        name = key(row["parent"])
        parent = aliases[name]
        standard = key(row["standard"])
        if same_node(row["standard"], row["parent"]):
            standard = parent
        candidates.append((row, name, parent, standard))
        if name not in blocked_roots and parent not in blocked_roots:
            proposed[standard].add(parent)

    accepted = []
    for row, name, parent, standard in candidates:
        existing = owners[standard]
        choices = proposed[standard]
        if (name in blocked_roots or parent in blocked_roots or
                (existing and existing != {parent}) or (not existing and len(choices) != 1)):
            audit.append(dict(stage="link", issue="conflicting_parent", proposal=row,
                              existing=sorted(existing), proposed=sorted(choices)))
        else:
            accepted.append(row)
    return accepted


def active_proposals(roots, rows):
    needed = {key(r["parent"]) for r in rows}
    needed.update(key(b["target"]) for b in roots if key(b["name"]) in needed)
    return [r for r in roots if key(r["name"]) in needed]

