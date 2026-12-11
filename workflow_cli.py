"""Inspect durable workflows and create consistent SQLite backups."""
import argparse
import json
import sqlite3

from storage import WorkflowStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=".variantpilot/workflows.sqlite3")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--list", action="store_true")
    action.add_argument("--history", metavar="PROPOSAL_ID")
    action.add_argument("--backup", metavar="NEW_FILE")
    args = parser.parse_args()
    try:
        store = WorkflowStore(args.db)
        if args.backup:
            store.backup(args.backup)
            print("Backup created. Restore by pointing VP_DB_PATH at a copy of this file while the app is stopped.")
        else:
            print(json.dumps(store.history(args.history) if args.history else store.list_runs(), indent=2))
    except sqlite3.Error as exc:
        parser.error(f"{args.db} can't be used as a workflow database: {exc}.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
