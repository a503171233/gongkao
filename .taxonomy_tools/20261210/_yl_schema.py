"""看 knowledge_nodes 结构与 qtype 树样例（只读）。"""
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

print('== knowledge_nodes 字段 ==')
print([r[1] for r in db.execute('pragma table_info(knowledge_nodes)')])

print('\n== qtype 树样例（T001，取前 6 行）==')
for r in db.execute(
        "select * from knowledge_nodes where tree_type='qtype' and teacher_id='T001' "
        "order by sort_order limit 6"):
    print(dict(r))

print('\n== 知识树“言语理解与表达”下的四级节点（T001）==')
q = """
with recursive p(node_id, name, parent_id, lvl, path) as (
  select node_id, name, parent_id, 1, name from knowledge_nodes
   where tree_type='knowledge' and teacher_id='T001' and parent_id=''
  union all
  select k.node_id, k.name, k.parent_id, p.lvl+1, p.path||'/'||k.name
    from knowledge_nodes k join p on k.parent_id=p.node_id
   where k.tree_type='knowledge' and k.teacher_id='T001'
)
select lvl, path from p where path like '言语理解%' and lvl>=3 order by path
"""
for r in db.execute(q):
    print(f"  L{r['lvl']} {r['path']}")
