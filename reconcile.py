"""Compare previously exported endpoint records without contacting devices."""
import argparse
import csv
from datetime import datetime, timedelta, timezone
import json
import re
import sys


ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
INVENTORY_FIELDS = ("device_id", "hostname", "os")
AGENT_FIELDS = (*INVENTORY_FIELDS, "last_seen")


def utc_timestamp(value):
    if "T" not in value:
        raise ValueError("expected an ISO 8601 timestamp with time and UTC offset")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("expected an ISO 8601 timestamp with time and UTC offset") from None
    if dt.utcoffset() is None:
        raise ValueError("timestamp must include a UTC offset")
    return dt.astimezone(timezone.utc)


def read_export(path, expected):
    with open(path, newline="", encoding="utf-8-sig") as stream:
        source = csv.DictReader(stream, strict=True)
        if not source.fieldnames or len(source.fieldnames) != len(expected) or set(source.fieldnames) != set(expected):
            raise ValueError(f"{path}: expected columns {', '.join(expected)}")
        result = {}
        for row in source:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"{path}:{source.line_num}: wrong number of columns")
            item = {key: value.strip() for key, value in row.items()}
            device_id = item["device_id"]
            if not ID.fullmatch(device_id):
                raise ValueError(f"{path}:{source.line_num}: invalid device_id")
            if device_id in result:
                raise ValueError(f"{path}:{source.line_num}: duplicate device_id {device_id}")
            if not item["hostname"].rstrip(".") or not item["os"]:
                raise ValueError(f"{path}:{source.line_num}: hostname and os cannot be blank")
            if "last_seen" in item:
                try:
                    item["last_seen"] = utc_timestamp(item["last_seen"])
                except ValueError as err:
                    raise ValueError(f"{path}:{source.line_num}: {err}") from None
            result[device_id] = item
    return result


def reconcile(inventory, agents, as_of, stale_days):
    rows = []
    cutoff = as_of - timedelta(days=stale_days)
    counts = {key: 0 for key in (
        "healthy", "missing_agent", "unregistered_agent", "stale_agent", "attribute_conflict"
    )}
    for device_id in sorted(inventory.keys() | agents.keys()):
        expected, observed = inventory.get(device_id), agents.get(device_id)
        flags, changed = [], []
        if observed is None:
            flags.append("missing_agent")
        else:
            if observed["last_seen"] > as_of:
                raise ValueError(f"last_seen exceeds --as-of for {device_id}")
            if expected is None:
                flags.append("unregistered_agent")
            if observed["last_seen"] < cutoff:
                flags.append("stale_agent")
            if expected is not None:
                for key in ("hostname", "os"):
                    left, right = expected[key], observed[key]
                    if key == "hostname":
                        left, right = left.rstrip("."), right.rstrip(".")
                    if left.casefold() != right.casefold():
                        changed.append(key)
                if changed:
                    flags.append("attribute_conflict")
        if not flags:
            flags.append("healthy")
        for flag in flags:
            counts[flag] += 1
        row = {"device_id": device_id, "flags": flags}
        if observed is not None:
            row["last_seen_utc"] = observed["last_seen"].isoformat()
        if changed:
            row["differing_fields"] = changed
        rows.append(row)
    return {
        "as_of_utc": as_of.isoformat(),
        "stale_after_days": stale_days,
        "devices": len(rows),
        "flag_counts": counts,
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory_csv")
    parser.add_argument("agent_csv")
    parser.add_argument("--as-of", required=True, help="ISO 8601 cutoff time with UTC offset")
    parser.add_argument("--stale-days", type=int, default=7, help="mark older observations stale (default: 7)")
    args = parser.parse_args()
    try:
        if not 1 <= args.stale_days <= 3650:
            raise ValueError("--stale-days must be between 1 and 3650")
        as_of = utc_timestamp(args.as_of)
        inventory = read_export(args.inventory_csv, INVENTORY_FIELDS)
        agents = read_export(args.agent_csv, AGENT_FIELDS)
        report = reconcile(inventory, agents, as_of, args.stale_days)
    except (OSError, ValueError, OverflowError, csv.Error) as err:
        print(f"reconcile: {err}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return int(report["flag_counts"]["healthy"] != report["devices"])


if __name__ == "__main__":
    raise SystemExit(main())
