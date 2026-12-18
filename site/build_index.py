"""Sample captioned figures from a gzipped NDJSON export for Figure Shuffle."""
import argparse
import gzip
import json
import random
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    parser.add_argument('index', type=Path)
    parser.add_argument('--size', type=int, default=32_000)
    args = parser.parse_args()
    if args.size < 1:
        parser.error('--size must be positive')
    rng = random.Random(42)
    rows = []
    with gzip.open(args.dataset, 'rb') as source:
        for i, line in enumerate(source, 1):
            slot = i - 1 if i <= args.size else rng.randrange(i)
            if slot < args.size:
                if i <= args.size:
                    rows.append(line)
                else:
                    rows[slot] = line
    catalog = []
    for line in rows:
        record = json.loads(line)
        name = record['file'].partition(':')[2]
        caption = record.get('caption')
        if caption and caption.strip() and name.lower().endswith(('.jpg', '.jpeg', '.png', '.gif', '.svg', '.webp', '.tif', '.tiff')):
            catalog.append([record['title'], name, caption, record.get('alt')])
    if not catalog:
        parser.error('No captioned image figures found')
    with args.index.open('x', encoding='utf-8') as output:
        json.dump(catalog, output, ensure_ascii=False, separators=(',', ':'))
    print(f'Indexed {len(catalog):,} figures')


if __name__ == '__main__':
    main()
