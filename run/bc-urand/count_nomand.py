```python
#!/usr/bin/env python3
# 统计每个时间的迁移页面变化（增量）
import argparse
import re
import sys
from collections import OrderedDict

def parse_blocks(path):
    blocks = []
    cur = None
    with open(path, 'r') as f:
        for ln in f:
            s = ln.strip()
            if not s:
                continue
            # 时间戳行：全数字
            if re.fullmatch(r'\d+', s):
                if cur:
                    blocks.append(cur)
                cur = {'timestamp': int(s)}
                continue
            parts = s.split()
            if len(parts) >= 2:
                key = parts[0]
                try:
                    val = int(parts[1])
                except ValueError:
                    # 忽略无法解析的值
                    continue
                cur[key] = val
    if cur:
        blocks.append(cur)
    return blocks

def compute_deltas(blocks):
    if not blocks:
        return [], []
    all_keys = OrderedDict()
    for b in blocks:
        for k in b:
            if k != 'timestamp':
                all_keys.setdefault(k, None)
    keys = list(all_keys.keys())
    rows = []
    prev = None
    for b in blocks:
        row = {'timestamp': b['timestamp']}
        for k in keys:
            val = b.get(k, 0)
            row[k] = val
            if prev is None:
                row[k + '_delta'] = 0
            else:
                row[k + '_delta'] = val - prev.get(k, 0)
        rows.append(row)
        prev = b
    return keys, rows

def print_table(keys, rows):
    # header
    hdr = ['timestamp']
    for k in keys:
        hdr.append(k)
        hdr.append(k + '_delta')
    print('\t'.join(hdr))
    for r in rows:
        out = [str(r['timestamp'])]
        for k in keys:
            out.append(str(r.get(k, 0)))
            out.append(str(r.get(k + '_delta', 0)))
        print('\t'.join(out))

def save_csv(keys, rows, csvfile):
    import csv
    hdr = ['timestamp']
    for k in keys:
        hdr.append(k)
        hdr.append(k + '_delta')
    with open(csvfile, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(hdr)
        for r in rows:
            row = [r['timestamp']]
            for k in keys:
                row.append(r.get(k, 0))
                row.append(r.get(k + '_delta', 0))
            w.writerow(row)

def main():
    ap = argparse.ArgumentParser(description='统计每个时间的迁移页面变化（增量）')
    ap.add_argument('logfile', help='pgstat log 文件路径')
    ap.add_argument('--csv', help='可选：导出到 CSV 文件')
    args = ap.parse_args()

    blocks = parse_blocks(args.logfile)
    keys, rows = compute_deltas(blocks)
    if not rows:
        print('未解析到记录')
        sys.exit(1)
    print_table(keys, rows)
    if args.csv:
        save_csv(keys, rows, args.csv)
        print(f'已保存 CSV: {args.csv}')

if __name__ == '__main__':
    main()