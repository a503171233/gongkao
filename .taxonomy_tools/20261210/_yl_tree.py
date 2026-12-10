"""打印 T001 qtype 树全貌（含题量），用于确定跨模块改挂的目标节点。"""
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

cnt = {r['node_id']: r['c'] for r in db.execute(
    "select category_id node_id, count(*) c from question_bank group by category_id")}
rows = db.execute(
    "select node_id, parent_id, name, category, sort_order from knowledge_nodes "
    "where tree_type='qtype' and teacher_id='T001'").fetchall()
by_id = {r['node_id']: r for r in rows}
kids = {}
for r in rows:
    kids.setdefault(r['parent_id'], []).append(r)


def walk(pid, depth):
    for r in sorted(kids.get(pid, []), key=lambda x: (x['sort_order'], x['node_id'])):
        print('  ' * depth + f"{r['name']} [{cnt.get(r['node_id'], 0)}] {r['node_id']}")
        walk(r['node_id'], depth + 1)


walk('', 0)
