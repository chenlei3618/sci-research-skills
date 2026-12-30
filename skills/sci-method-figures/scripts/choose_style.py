"""Choose one of the caller's equally suitable visual alternatives, reproducibly."""
import argparse
import hashlib
import json


def choose(paper, role, choices, avoid=()):
    """Rank by a per-candidate digest so reordering or dropping losers is harmless."""
    if not all(s.strip() for s in (paper, role)):
        raise ValueError("paper and role must be nonempty")
    pool = {s.strip() for s in choices}
    if not pool or "" in pool:
        raise ValueError("provide at least one nonempty candidate")
    eligible = pool.difference(s.strip() for s in avoid) or pool

    def rank(candidate):
        key = json.dumps([paper.strip(), role.strip(), candidate], ensure_ascii=False)
        return hashlib.sha256(key.encode("utf-8")).digest(), candidate

    return max(eligible, key=rank)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper", required=True, help="stable manuscript identifier")
    parser.add_argument("--role", required=True, help="shared design purpose, not figure number")
    parser.add_argument("--avoid", action="append", default=[], help="recent choice, repeatable")
    parser.add_argument("choices", nargs="+", help="already screened candidate labels")
    args = parser.parse_args()
    try:
        print(choose(args.paper, args.role, args.choices, args.avoid))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
