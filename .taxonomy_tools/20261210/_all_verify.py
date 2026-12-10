"""全库校验：树层级、各模块考点覆盖、父子一致性。"""
import collections
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

for t in ('T001', 'T002'):
    rows = db.execute("select node_id, parent_id from knowledge_nodes "
                      "where teacher_id=? and tree_type='qtype'", (t,)).fetchall()
    by = {r['node_id']: r['parent_id'] for r in rows}
    lv = collections.Counter()
    for nid in by:
        d, cur, seen = 1, nid, set()
        while by.get(cur) and cur not in seen:
            seen.add(cur)
            cur = by[cur]
            d += 1
        lv[d] += 1
    print(f'{t} 节点 {len(rows)} 分布 {dict(sorted(lv.items()))}')

rows = db.execute("select node_id, parent_id, name from knowledge_nodes "
                  "where teacher_id='T001' and tree_type='qtype'").fetchall()
by = {r['node_id']: r for r in rows}


def top_of(nid):
    cur = nid
    while by[cur]['parent_id']:
        cur = by[cur]['parent_id']
    return by[cur]['name']


def lvl_of(nid):
    d, cur = 1, nid
    while by[cur]['parent_id']:
        cur = by[cur]['parent_id']
        d += 1
    return d


cnt = {r['category_id']: r['c'] for r in db.execute(
    "select category_id, count(*) c from question_bank where enabled=1 group by category_id")}

agg = collections.defaultdict(lambda: [0, 0])   # module -> [l4_nodes, l4_questions]
lvl_q = collections.defaultdict(int)
for nid, r in by.items():
    d = lvl_of(nid)
    lvl_q[(top_of(nid), d)] += cnt.get(nid, 0)
    if d == 4:
        agg[top_of(nid)][0] += 1
        agg[top_of(nid)][1] += cnt.get(nid, 0)

print('\n模块 / 层级 -> 题量')
for (mod, d), c in sorted(lvl_q.items()):
    if c:
        print(f'  {mod} L{d}: {c}')

print('\n== 各模块考点覆盖 ==')
for mod, (n4, q4) in agg.items():
    print(f'  {mod}: 考点 {n4} 个，挂载 {q4} 题')

print('\n启用题量:', db.execute("select count(*) c from question_bank where enabled=1").fetchone()['c'])
print('仍挂子题型层(enabled):', sum(c for (mod, d), c in lvl_q.items() if d == 3))
