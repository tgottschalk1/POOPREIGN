"""Merge boss param specifications, rejecting row collisions before writing regulation."""
import json
import sys
from pathlib import Path


def merge(output, inputs):
    rows, owners = [], {}
    for source in inputs:
        for row in json.loads(Path(source).read_text())["rows"]:
            key = (row["param"], row["id"])
            if key in owners:
                raise ValueError(f"duplicate {key}: {owners[key]} and {source}")
            owners[key] = source
            rows.append(row)
    Path(output).write_text(json.dumps({"rows": rows}, indent=2))
    print(f"merged {len(inputs)} specifications: {len(rows)} rows -> {output}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit("usage: merge_param_specs.py <output.json> <spec.json> ...")
    merge(sys.argv[1], sys.argv[2:])
