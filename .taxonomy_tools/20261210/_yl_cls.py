"""言语理解四级考点分类（只读，结果写 /data/_yl_result.json）。

用法：
  RULE_ONLY=1 python3 /data/_yl_cls.py     # 只跑规则，看覆盖率
  python3 /data/_yl_cls.py                 # 规则 + 模型补全
"""
import collections
import json
import os
import re
import sqlite3
import sys
import time

DB = '/data/study.db'
OUT = '/data/_yl_result.json'
MODEL = 'junie-lite'
RULE_ONLY = os.environ.get('RULE_ONLY') == '1'

# 15 个题型 -> 第四层考点（与 knowledge 树 T001 的四级节点一一对应）
KP = {
    '实词辨析': ['语素分析法', '搭配对象', '程度轻重', '呼应点定位'],
    '成语辨析': ['望文生义黑名单', '褒贬误用黑名单', '对象错配黑名单', '近义成语对比'],
    '关联关系': ['转折关系', '因果关系', '递进关系', '并列关系'],
    '语境分析': ['解释关系', '反对关系', '隐性呼应'],
    '多空综合策略': ['先易后难排除', '多空联动验证', '跳过标记法'],
    '主旨概括': ['总分结构', '转折结构', '因果结构', '并列结构', '干扰项三特征'],
    '意图判断': ['对策优先原则', '主旨同义原则', '呼吁引导识别'],
    '细节理解': ['偷换概念', '无中生有', '绝对化陷阱', '强加因果/时态'],
    '词句理解': ['代词就近指代', '词语语境义', '句子含义还原'],
    '态度观点': ['观点引导词', '隐含态度判断', '引用观点区分', '未表态选项'],
    '标题选择题': ['新闻类标题', '议论文标题', '说明文标题'],
    '语句排序': ['首句排除法', '捆绑集团', '逻辑顺序验证'],
    '语句填空': ['首空总起句', '中空衔接句', '尾空总结句'],
    '接语选择': ['尾句话题延续', '回头话排除', '新话题无关排除'],
    '篇章阅读策略': ['按题定位法', '路标信息利用', '末题全局处理'],
}

BLANK_CHARS = set(' \t\u3000\u00a0_＿—')


def blank_spans(text):
    """找出题干中的填空位（连续空白/下划线），返回 [(start, end)]。"""
    spans, i, n = [], 0, len(text)
    while i < n:
        if text[i] in BLANK_CHARS:
            j = i
            while j < n and text[j] in BLANK_CHARS:
                j += 1
            if j - i >= 2:
                spans.append((i, j))
            i = j
        else:
            i += 1
    return spans


def rule_kp(lv3, q, analysis):
    """高置信度规则；返回 (考点, 依据) 或 (None, '')。"""
    text = q + '\n' + analysis

    if lv3 == '语句填空':
        spans = blank_spans(q)
        if spans:
            start, end = spans[0]
            ratio = start / max(len(q), 1)
            tail = (len(q) - end) / max(len(q), 1)
            if ratio <= 0.12:
                return '首空总起句', f'空位在开头（{start}/{len(q)}）'
            if tail <= 0.15:
                return '尾空总结句', f'空位在结尾（剩 {len(q) - end} 字）'
            return '中空衔接句', f'空位在中部（{start}/{len(q)}）'
        return None, ''

    if lv3 == '细节理解':
        score = {
            '偷换概念': len(re.findall('偷换概念|偷换|概念替换', analysis)),
            '无中生有': len(re.findall('无中生有|并未提及|文中未|未提及', analysis)),
            '绝对化陷阱': len(re.findall('绝对|过于肯定|表述绝对|一定|必然', analysis)),
            '强加因果/时态': len(re.findall('强加因果|因果倒置|偷换时态|时态|已然|未然', analysis)),
        }
        best = max(score, key=score.get)
        if score[best] >= 2 and sum(score.values()) >= 3:
            return best, f'解析错项特征命中 {score[best]} 次'
        return None, ''

    if lv3 == '关联关系':
        order = [('转折关系', '转折'), ('因果关系', '因果|因此|所以'),
                 ('递进关系', '递进|更|甚至'), ('并列关系', '并列|同时|以及')]
        hits = [(k, len(re.findall(p, text))) for k, p in order]
        hits.sort(key=lambda x: -x[1])
        if hits[0][1] > 0 and hits[0][1] > hits[1][1]:
            return hits[0][0], f'关联词线索命中 {hits[0][1]} 次'
        return None, ''

    if lv3 == '语句排序':
        if re.search('首句', analysis):
            return '首句排除法', '解析出现“首句”'
        if re.search('捆绑|集团', analysis):
            return '捆绑集团', '解析出现“捆绑/集团”'
        return None, ''

    if lv3 == '接语选择':
        if re.search('尾句|话题', analysis):
            return '尾句话题延续', '解析出现“尾句/话题”'
        return None, ''

    return None, ''


def load_rows():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    rows = db.execute(
        "select q.id, q.question, q.options, q.analysis, n.name lv3 from question_bank q "
        "join knowledge_nodes n on q.category_id=n.node_id "
        "where n.tree_type='qtype' and n.teacher_id='T001' "
        "and n.name in ({}) and n.parent_id in ("
        "  select node_id from knowledge_nodes where tree_type='qtype' and teacher_id='T001' "
        "  and parent_id in (select node_id from knowledge_nodes where tree_type='qtype' "
        "    and teacher_id='T001' and name in ('言语理解','言语理解与表达'))) "
        "order by n.name, q.id".format(','.join('?' * len(KP))), list(KP)).fetchall()
    return [dict(r) for r in rows]


def ask_llm(rows, lv3, tcfg, call_llm):
    cand = KP[lv3]
    items = []
    for r in rows:
        items.append({
            'id': r['id'],
            '题干': (r['question'] or '')[:420],
            '选项': (r['options'] or '')[:260],
            '解析': (r['analysis'] or '')[:260],
        })
    sys_p = ('你是公考行测言语理解教研员。为每道题从给定考点中选出唯一最贴切的一个。'
             '只能使用给定列表里的原文名称，禁止自造。只输出 JSON 数组，不要解释。')
    user_p = (f'题型：{lv3}\n考点列表：{json.dumps(cand, ensure_ascii=False)}\n'
              f'题目：{json.dumps(items, ensure_ascii=False)}\n'
              '输出格式：[{"id": 题号, "kp": "考点"}]')
    raw = call_llm([{'role': 'system', 'content': sys_p}, {'role': 'user', 'content': user_p}],
                   tcfg, max_tokens=1500, temperature=0, model=MODEL)
    raw = (raw or '').strip()
    m = re.search(r'\[.*\]', raw, re.S)
    if not m:
        raise ValueError(f'返回不是 JSON 数组：{raw[:200]}')
    data = json.loads(m.group(0))
    out = {}
    for it in data:
        kp = str(it.get('kp', '')).strip()
        if kp in cand:
            out[int(it.get('id'))] = kp
    return out, raw


def main():
    rows = load_rows()
    print('题目总数:', len(rows))
    by_lv3 = collections.defaultdict(list)
    for r in rows:
        by_lv3[r['lv3']].append(r)

    result = {}
    for lv3, rs in by_lv3.items():
        rule_hit = 0
        for r in rs:
            kp, why = rule_kp(lv3, r['question'] or '', r['analysis'] or '')
            if kp:
                result[r['id']] = {'lv3': lv3, 'kp': kp, 'src': 'rule', 'why': why}
                rule_hit += 1
        print(f'{lv3}: 共 {len(rs)}，规则命中 {rule_hit}，待模型 {len(rs) - rule_hit}')

    if RULE_ONLY:
        json.dump(result, open(OUT, 'w'), ensure_ascii=False, indent=1)
        print('规则版已写入', OUT)
        return

    from poc.config import Config
    from poc.llm import call_llm
    tcfg = Config().get_teacher('T001')

    # 语句填空的空位位置是客观事实，规则优先；其余题型全量过模型，
    # 规则结果保留为 rule_kp 供对照，冲突时以模型为准并标记 conflict。
    for lv3, rs in by_lv3.items():
        if lv3 == '语句填空':
            todo = [r for r in rs if r['id'] not in result]
        else:
            todo = list(rs)
        if not todo:
            continue
        for i in range(0, len(todo), 8):
            batch = todo[i:i + 8]
            for attempt in range(3):
                try:
                    got, raw = ask_llm(batch, lv3, tcfg, call_llm)
                    break
                except Exception as e:
                    print(f'  ! {lv3} 批次{i // 8} 第{attempt + 1}次失败: {e}')
                    got, raw = {}, ''
                    time.sleep(3)
            for r in batch:
                if r['id'] in got:
                    prev = result.get(r['id'])
                    item = {'lv3': lv3, 'kp': got[r['id']], 'src': 'llm', 'why': ''}
                    if prev:
                        item['rule_kp'] = prev['kp']
                        item['conflict'] = prev['kp'] != got[r['id']]
                    result[r['id']] = item
                else:
                    prev = result.get(r['id'])
                    item = {'lv3': lv3, 'kp': prev['kp'] if prev else KP[lv3][0],
                            'src': 'rule' if prev else 'fallback',
                            'why': prev['why'] if prev else '模型未给出，落到默认考点'}
                    result[r['id']] = item
            print(f'  {lv3} 批次{i // 8}: 完成 {len(got)}/{len(batch)}')
            json.dump(result, open(OUT, 'w'), ensure_ascii=False, indent=1)

    print('\n== 来源统计 ==')
    print(collections.Counter(v['src'] for v in result.values()))
    conf = {k: v for k, v in result.items() if v.get('conflict')}
    print('\n== 规则与模型冲突（已按模型为准）==', len(conf))
    for k, v in conf.items():
        print(f"  #{k} {v['lv3']}: 规则={v['rule_kp']} 模型={v['kp']}")
    print('\n== 考点分布 ==')
    cnt = collections.Counter((v['lv3'], v['kp']) for v in result.values())
    for (lv3, kp), c in sorted(cnt.items(), key=lambda x: (x[0][0], -x[1])):
        print(f'  {lv3} / {kp}: {c}')


if __name__ == '__main__':
    main()
