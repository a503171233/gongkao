"""核对 判断推理 各子题型当前题量与 L3 残留题。"""
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

print('== 判断推理 子题型题量 ==')
for r in db.execute("""
select n.name lv3, count(q.id) c from knowledge_nodes n
 left join question_bank q on q.category_id=n.node_id and q.enabled=1
 where n.tree_type='qtype' and n.teacher_id='T001'
   and n.parent_id in (select node_id from knowledge_nodes where tree_type='qtype'
        and teacher_id='T001' and parent_id in (select node_id from knowledge_nodes
            where tree_type='qtype' and teacher_id='T001' and name='判断推理'))
 group by n.node_id order by c desc"""):
    print(f"  {r['lv3']}: {r['c']}")

print('\n== 仍挂 L3 的 17 题 ==')
for r in db.execute("""
select q.id, n.name lv3, q.knowledge_point, substr(q.question,1,40) q
  from question_bank q join knowledge_nodes n on q.category_id=n.node_id
 where n.tree_type='qtype' and q.enabled=1
   and n.parent_id in (select node_id from knowledge_nodes where tree_type='qtype'
        and teacher_id='T001' and parent_id in (select node_id from knowledge_nodes
            where tree_type='qtype' and teacher_id='T001' and name='判断推理'))
 order by n.name, q.id"""):
    print(f"  #{r['id']} {r['lv3']} [{r['knowledge_point']}] {r['q']}")
