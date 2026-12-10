"""检查【材料】题分布与重复题。"""
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

print('== 言语理解含【材料】的题（按题型） ==')
for r in db.execute(
        "select n.name lv3, count(*) c from question_bank q "
        "join knowledge_nodes n on q.category_id=n.node_id "
        "where n.tree_type='qtype' and n.teacher_id='T001' and q.question like '%【材料】%' "
        "and n.parent_id in (select node_id from knowledge_nodes where tree_type='qtype' "
        " and parent_id in (select node_id from knowledge_nodes where tree_type='qtype' "
        "  and teacher_id='T001' and name='言语理解')) group by n.node_id order by c desc"):
    print(dict(r))

print('\n== 重复题干（同题干>1） ==')
for r in db.execute(
        "select substr(question,1,40) head, count(*) c, group_concat(id) ids "
        "from question_bank where category='言语理解' group by question having c>1 order by c desc limit 10"):
    print(dict(r))
