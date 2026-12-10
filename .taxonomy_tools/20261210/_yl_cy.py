"""成语辨析 18 题：逐题判定设错类型，结果写 /data/_yl_cy.json。"""
import collections
import json
import sqlite3
import time

from poc.config import Config
from poc.llm import call_llm

MODEL = 'junie-lite'
CAND = ['望文生义黑名单', '褒贬误用黑名单', '对象错配黑名单', '近义成语对比']
# 模型常省略"黑名单"后缀，用前缀归一
ALIAS = [('望文生义', '望文生义黑名单'), ('褒贬', '褒贬误用黑名单'),
         ('对象错配', '对象错配黑名单'), ('适用对象', '对象错配黑名单'),
         ('近义', '近义成语对比')]

SYS = ('你是公考行测言语理解教研员，擅长判断逻辑填空的设错方式。'
       '只输出一个考点名称，不要解释、不要标点。')

TPL = """题型：逻辑填空·成语辨析

判据（只能选其一）：
1. 望文生义黑名单——错误选项把成语按字面意思理解后误用（如"差强人意""首当其冲""七月流火"）
2. 褒贬误用黑名单——感情色彩与语境不符（褒词贬用、贬词褒用、中性词误用）
3. 对象错配黑名单——适用对象/范围/主体与语境不匹配（如"炙手可热"指人、"美轮美奂"指建筑）
4. 近义成语对比——主要靠辨析近义成语的语义侧重、程度、范围差别定答案

要求：先看错误选项错在哪里，再看解析强调什么；多类型并存时取解析重点强调的那个；
解析缺失时依据选项本身最可能的设错点判断。

题干：{q}
选项：{o}
解析：{a}

只输出以下之一：望文生义黑名单 / 褒贬误用黑名单 / 对象错配黑名单 / 近义成语对比"""


def main():
    db = sqlite3.connect('/data/study.db')
    db.row_factory = sqlite3.Row
    rows = db.execute(
        "select q.id, q.question, q.options, q.analysis from question_bank q "
        "join knowledge_nodes n on q.category_id=n.node_id "
        "where n.name='成语辨析' and n.tree_type='qtype' and n.teacher_id='T001' "
        "order by q.id").fetchall()

    tcfg = Config().get_teacher('T001')
    out, bad = {}, []
    for r in rows:
        prompt = TPL.format(q=(r['question'] or '')[:700],
                            o=(r['options'] or '')[:400],
                            a=(r['analysis'] or '')[:500] or '（无解析）')
        kp = ''
        for attempt in range(3):
            try:
                raw = call_llm([{'role': 'system', 'content': SYS},
                                {'role': 'user', 'content': prompt}],
                               tcfg, max_tokens=30, temperature=0, model=MODEL) or ''
                for pre, full in ALIAS:
                    if pre in raw:
                        kp = full
                        break
                if kp:
                    break
                print(f"#{r['id']} 返回无法识别: {raw[:60]!r}")
            except Exception as e:
                print(f"#{r['id']} 第{attempt + 1}次失败: {e}")
                time.sleep(3)
        if not kp:
            bad.append(r['id'])
            kp = '近义成语对比'
        out[str(r['id'])] = kp
        print(f"#{r['id']} -> {kp}")
        json.dump(out, open('/data/_yl_cy.json', 'w'), ensure_ascii=False, indent=1)

    print('\n失败回落:', bad)
    print(collections.Counter(out.values()))


if __name__ == '__main__':
    main()
