"""写库后校验：树层级、题量分布、父子一致性。"""
import collections
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

for teacher in ('T001', 'T002'):
    rows = db.execute("select node_id, parent_id, name from knowledge_nodes "
                      "where teacher_id=? and tree_type='qtype'", (teacher,)).fetchall()
    by_id = {r['node_id']: r['parent_id'] for r in rows}
    lvl = collections.Counter()
    for nid in by_id:
        d, cur, seen = 1, nid, set()
        while by_id.get(cur) and cur not in seen:
            seen.add(cur)
            cur = by_id[cur]
            d += 1
        lvl[d] += 1
    print(f'{teacher} 节点总数 {len(rows)} 层级分布 {dict(sorted(lvl.items()))}')

print('\n== 各模块题量（T001 分类树） ==')
q = """
with recursive t(node_id, name, parent_id, lvl, top) as (
  select node_id, name, parent_id, 1, name from knowledge_nodes
   where tree_type='qtype' and teacher_id='T001' and parent_id=''
  union all
  select k.node_id, k.name, k.parent_id, t.lvl+1, t.top
    from knowledge_nodes k join t on k.parent_id=t.node_id
   where k.tree_type='qtype' and k.teacher_id='T001'
)
select t.top, count(distinct q.id) c from t
 join question_bank q on q.category_id=t.node_id
 group by t.top order by c desc
"""
for r in db.execute(q):
    print(f"  {r['top']}: {r['c']}")

print('\n== 言语理解 考点分布（叶子） ==')
q2 = """
with recursive t(node_id, name, parent_id, lvl, path) as (
  select node_id, name, parent_id, 1, name from knowledge_nodes
   where tree_type='qtype' and teacher_id='T001' and name='言语理解'
  union all
  select k.node_id, k.name, k.parent_id, t.lvl+1, t.path||'/'||k.name
    from knowledge_nodes k join t on k.parent_id=t.node_id
   where k.tree_type='qtype' and k.teacher_id='T001'
)
select t.path, count(q.id) c from t left join question_bank q on q.category_id=t.node_id
 where t.lvl=4 group by t.node_id order by t.path
"""
total = 0
for r in db.execute(q2):
    total += r['c']
    print(f"  {r['path']}: {r['c']}")
print('  考点层合计:', total)

print('\n== 一致性检查 ==')
bad = db.execute(
    "select count(*) c from question_bank q join knowledge_nodes n on q.category_id=n.node_id "
    "where n.tree_type='qtype' and n.name like '言语%' ").fetchone()['c']
print('  category_id 指向父级“言语理解”的题:', bad)
print('  启用题量:', db.execute("select count(*) c from question_bank where enabled=1").fetchone()['c'])
print('  总题量:', db.execute("select count(*) c from question_bank").fetchone()['c'])
print('  knowledge_point 与 category_id 叶子名一致:',
      db.execute("select count(*) c from question_bank q join knowledge_nodes n on q.category_id=n.node_id "
                 "where q.category='言语理解' and q.knowledge_point=n.name").fetchone()['c'])
