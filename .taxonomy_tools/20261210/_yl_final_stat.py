"""最终统计：课程分类分布、各题型考点分布（用于报告）。"""
import collections
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

print('== 课程分类分布 ==')
for r in db.execute("select category, count(*) c from question_bank where enabled=1 "
                    "group by category order by c desc"):
    print(f"  {r['category'] or '(空)'}: {r['c']}")

print('\n== 言语理解 模块/题型/考点 ==')
q = """
with recursive t(node_id, name, parent_id, lvl, path) as (
  select node_id, name, parent_id, 1, name from knowledge_nodes
   where tree_type='qtype' and teacher_id='T001' and name='言语理解'
  union all
  select k.node_id, k.name, k.parent_id, t.lvl+1, t.path||'/'||k.name
    from knowledge_nodes k join t on k.parent_id=t.node_id
   where k.tree_type='qtype' and k.teacher_id='T001'
)
select t.path, t.lvl, count(q.id) c from t left join question_bank q on q.category_id=t.node_id
 group by t.node_id order by t.path
"""
for r in db.execute(q):
    print(f"  L{r['lvl']} {r['path']}: {r['c']}")
