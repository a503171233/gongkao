"""成语辨析：按解析证据词判定设错类型（模型结果兜底），写 /data/_yl_cy.json。"""
import collections
import json
import re
import sqlite3

db = sqlite3.connect('/data/study.db')
db.row_factory = sqlite3.Row
base = json.load(open('/data/_yl_result.json'))

# 写库后题目已下沉到考点层，按“父节点=成语辨析”取，兼容写库前后
rows = db.execute(
    "select q.id, q.question, q.options, q.answer, q.analysis from question_bank q "
    "join knowledge_nodes n on q.category_id=n.node_id "
    "where n.tree_type='qtype' and n.teacher_id='T001' "
    "and (n.name='成语辨析' or n.parent_id in ("
    "  select node_id from knowledge_nodes where tree_type='qtype' "
    "  and teacher_id='T001' and name='成语辨析')) order by q.id").fetchall()


def judge(analysis, options):
    a = analysis or ''
    # 证据优先级：感情色彩 > 望文生义 > 对象错配 > 近义辨析
    if re.search('感情色彩|褒义|贬义|褒词贬用|贬词褒用|褒贬', a):
        return '褒贬误用黑名单', '解析点明感情色彩/褒贬'
    if re.search('望文生义|字面意思|容易误解', a):
        return '望文生义黑名单', '解析点明望文生义'
    if re.search('适用对象|搭配对象|对象不当|主体不当|多用来形容|用于形容', a):
        return '对象错配黑名单', '解析点明适用对象/范围'
    return None, ''


out = {}
print(f"{'题号':<6}{'考点':<16}依据")
for r in rows:
    kp, why = judge(r['analysis'], r['options'])
    if not kp:
        prev = base.get(str(r['id']), {}).get('kp', '近义成语对比')
        kp, why = prev, '模型判定（无证据词）'
    out[str(r['id'])] = kp
    print(f"#{r['id']:<5}{kp:<16}{why}")

json.dump(out, open('/data/_yl_cy.json', 'w'), ensure_ascii=False, indent=1)
print('\n分布:', dict(collections.Counter(out.values())))
