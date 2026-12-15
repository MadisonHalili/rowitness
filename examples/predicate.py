"""Synthetic bug: duplicate identifiers with conflicting values."""
import csv
import sys
seen = {}
with open(sys.argv[1], encoding='utf-8-sig', newline='') as stream:
    for row in csv.DictReader(stream):
        key = row['id']
        if key in seen and seen[key] != row['value']:
            print('CONFLICTING_DUPLICATE_ID', file=sys.stderr)
            sys.exit(42)
        seen[key] = row['value']
