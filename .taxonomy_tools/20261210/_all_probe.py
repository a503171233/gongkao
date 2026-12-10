"""其余模块：知识树深度 + 各子题型现有知识点标签分布。"""
import collections
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

print('== knowledge 树各模块深度 ==')
rows = db.execute("select node_id, parent_id, name from knowledge_nodes "
                  "where tree_type='knowledge' and teacher_id='T001'").fetchall()
by_id = {r['node_id']: r['parent_id'] for r in rows}
name = {r['node_id']: r['name'] for r in rows}
lvl = {}
for nid in by_id:
    d, cur, seen = 1, nid, set()
    while by_id.get(cur) and cur not in seen:
        seen.add(cur)
        cur = by_id[cur]
        d += 1
    lvl[nid] = d
top = collections.Counter()
for nid, d in lvl.items():
    cur = nid
    while by_id.get(cur):
        cur = by_id[cur]
    top[(name[cur], d)] += 1
for (t, d), c in sorted(top.items()):
    print(f'  {t} L{d}: {c}')

print('\n== 各子题型现有 knowledge_point 标签（前 6 个）==')
q = """
select parent.name lv2, n.name lv3, q.knowledge_point kp, count(*) c
  from question_bank q
  join knowledge_nodes n on q.category_id=n.node_id
  join knowledge_nodes parent on n.parent_id=parent.node_id
  join knowledge_nodes root on parent.parent_id=root.node_id
 where root.name in ('判断推理','资料分析','数量关系','常识判断')
 group by n.node_id, q.knowledge_point order by root.name, parent.name, n.name, c desc
"""
cur = None
for r in db.execute(q):
    if (r['lv2'], r['lv3']) != cur:
        cur = (r['lv2'], r['lv3'])
        print(f"\n[{r['lv2']} / {r['lv3']}]")
    print(f"    {r['kp']}: {r['c']}")
