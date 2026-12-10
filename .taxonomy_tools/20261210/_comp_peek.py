"""看综合分析类题目的设问与选项，判断考点该怎么切。"""
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row
for r in db.execute(
        "select q.id, q.question, q.options, q.analysis from question_bank q "
        "join knowledge_nodes n on q.category_id=n.node_id "
        "where n.name='综合分析策略' and n.tree_type='qtype' and n.teacher_id='T001' "
        "order by q.id limit 5"):
    print(f"#{r['id']} {r['question'][:120]!r}")
    print('   opt:', (r['options'] or '')[:300])
    print('   ana:', (r['analysis'] or '（无）')[:120])
