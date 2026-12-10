"""分类结果分布 + 抽样。"""
import collections
import json
import sqlite3

res = json.load(open('/data/_all_result.json'))
db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

by = collections.defaultdict(collections.Counter)
src = collections.Counter()
for qid, v in res.items():
    if v['src'] == 'skip':
        src['skip'] += 1
        continue
    by[v['lv3']][v['kp']] += 1
    src[v['src']] += 1

for lv3 in sorted(by):
    total = sum(by[lv3].values())
    print(f'\n[{lv3}] {total}')
    for kp, c in by[lv3].most_common():
        print(f'   {kp}: {c}')

print('\n来源:', dict(src))

print('\n== 抽样（每题型 1 条，看解析与判定是否吻合）==')
seen = set()
for qid, v in sorted(res.items(), key=lambda x: int(x[0])):
    if v['src'] == 'skip' or v['lv3'] in seen:
        continue
    seen.add(v['lv3'])
    r = db.execute("select question, analysis from question_bank where id=?", (int(qid),)).fetchone()
    print(f"\n#{qid} {v['lv3']} -> {v['kp']} ({v['src']})")
    print('  Q:', (r['question'] or '').replace('\n', ' ')[:90])
    print('  A:', (r['analysis'] or '（无）').replace('\n', ' ')[:110])
