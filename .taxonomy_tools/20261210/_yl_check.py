"""核对疑似错标的题：完整题干 + 选项 + 现有分类。"""
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

ids = [751, 1099, 1024, 658, 837, 641, 963, 140, 407, 870]
for i in ids:
    r = db.execute(
        "select q.id, q.question, q.options, q.answer, q.category, n.name lv3, q.knowledge_point "
        "from question_bank q left join knowledge_nodes n on q.category_id=n.node_id where q.id=?",
        (i,)).fetchone()
    if not r:
        print(f'#{i} 不存在')
        continue
    print(f"\n===== #{r['id']} 分类={r['category']}/{r['lv3']} 知识点={r['knowledge_point']}")
    print('题干:', (r['question'] or '').replace('\n', ' ')[:260])
    print('选项:', (r['options'] or '').replace('\n', ' | ')[:260])
    print('答案:', r['answer'])

print('\n== “测试题”类数据 ==')
for r in db.execute("select id, question, category from question_bank where question like '%测试题%' limit 20"):
    print(dict(r))
