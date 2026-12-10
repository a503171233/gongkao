"""无证据跳过题的分布（按子题型）。"""
import collections
import json

res = json.load(open('/data/_all_result.json'))
c = collections.Counter(v['lv3'] for v in res.values() if v['src'] == 'skip')
print('合计', sum(c.values()))
for k, n in c.most_common():
    print(f'  {k}: {n}')
print('\n明细:')
for k, v in res.items():
    if v['src'] == 'skip':
        print(f"  #{k} {v['lv3']}")
