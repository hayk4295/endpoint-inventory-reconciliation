# Endpoint Inventory Reconciliation

Check whether the endpoints in a previously exported asset register match an endpoint agent export. The tool reads two local CSV files and prints a JSON report. It never contacts an endpoint, changes either input, or uploads the report. All example devices are fictional.

Requires Python 3.9+; no third-party packages.

```sh
python reconcile.py inventory.example.csv agents.example.csv --as-of 2026-12-14T10:00:00Z
python -m unittest -v
```

The example reports five device IDs: two healthy, one missing from the agent export, one unregistered agent, and one agent that is both stale and has mismatched attributes. Compare counts by flag, not their sum: a device can have several findings. The reconciliation command exits 0 for no findings, 1 for findings, or 2 for invalid inputs without printing a partial report.

Supply exactly these columns (order doesn't matter):

- Inventory: `device_id,hostname,os`.
- Agent export: `device_id,hostname,os,last_seen`; timestamps must include an offset.

Use a permanent ID that both exports share. IDs are case-sensitive. Duplicate IDs in either export stop the run; do not join on a reused hostname or silently pick the newest duplicate. Hostname case and trailing dots are ignored; OS labels are compared case-insensitively but not mapped to organizational aliases. A record is stale if its timestamp is strictly older than the configured threshold at `--as-of`; exact-threshold records are not stale. A timestamp in the future relative to `--as-of` is treated as an input error.

A finding is a lead, not a diagnosis. For example, a device retired yesterday might still appear in the register. Use appropriately redacted exports and keep even the device IDs in the JSON report private unless you are authorized to share them.

## Try it

Copy the inventory and change the hostname and OS of `lab-017` to agree with the agent export. Rerun the report; the conflict should disappear, but the stale finding should stay. Then try `--stale-days 14` and explain why it changes that result.
