"""核对 #667/#963 与测试题状态、enabled 分布。"""
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row

for i in (667, 963, 1024, 1099):
    r = db.execute("select id, question, options, material, category, knowledge_point, enabled "
                   "from question_bank where id=?", (i,)).fetchone()
    print(f"\n===== #{r['id']} enabled={r['enabled']} 分类={r['category']} 知识点={r['knowledge_point']}")
    print('题干:', (r['question'] or '').replace('\n', ' ')[:300])
    print('材料:', (r['material'] or '')[:300])
    print('选项:', (r['options'] or '').replace('\n', ' | ')[:200])

print('\n== 测试题 enabled 状态 ==')
for r in db.execute("select id, question, enabled, category from question_bank "
                    "where question like '%测试题%' order by id"):
    print(dict(r))

print('\n== 总题量 / enabled 分布 ==')
for r in db.execute("select enabled, count(*) c from question_bank group by enabled"):
    print(dict(r))
