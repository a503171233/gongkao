"""图形推理题抽样：看题干/解析能否支撑考点判定。"""
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row
for lv3 in ('位置规律', '特殊规律', '空间重构'):
    print(f'\n===== {lv3} =====')
    for r in db.execute(
            "select q.id, q.question, q.options, q.analysis from question_bank q "
            "join knowledge_nodes n on q.category_id=n.node_id "
            "where n.name=? and n.tree_type='qtype' and n.teacher_id='T001' "
            "order by q.id limit 4", (lv3,)):
        print(f"#{r['id']} {r['question'][:70]!r}")
        print('   opt:', (r['options'] or '')[:90])
        print('   ana:', (r['analysis'] or '（无解析）')[:160])
