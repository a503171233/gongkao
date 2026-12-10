"""还原 179 道言语理解题的“课程分类(category)”原值，只保留分类树/知识点改动。"""
import json
import os
import sqlite3

APPLY = os.environ.get('APPLY') == '1'
BAK = '/data/study.db.bak.20261210-162009'
res = json.load(open('/data/_yl_result.json'))
skip = {751, 1099, 1024, 658, 837} | set(range(634, 645))
ids = [int(k) for k in res if int(k) not in skip]

bak = sqlite3.connect(BAK)
orig = {r[0]: r[1] for r in bak.execute(
    f"select id, category from question_bank where id in ({','.join('?' * len(ids))})", ids)}

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row
changed = []
for i in ids:
    cur = db.execute("select category from question_bank where id=?", (i,)).fetchone()['category']
    if cur != orig.get(i):
        changed.append((i, cur, orig.get(i)))

print('需要还原的题:', len(changed))
for i, cur, old in changed[:10]:
    print(f'  #{i} {cur} -> {old}')

if APPLY and changed:
    with db:
        db.executemany("update question_bank set category=? where id=?",
                       [(old, i) for i, cur, old in changed])
    print('已还原', len(changed), '条')

print('\n== 还原后课程分类分布（enabled=1） ==')
for r in db.execute("select category, count(*) c from question_bank where enabled=1 "
                    "group by category order by c desc"):
    print(f"  {r['category'] or '(空)'}: {r['c']}")
