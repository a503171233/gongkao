#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gwy-zhenti 试卷 Markdown 解析器 v2（系统级导入）.

v2 相比试点版的关键改进：
1. 材料归属双轨规则：段内题数≤6 全归属；>6 用题干-材料关键词重合度筛选
   （仓库浙江卷"材料2"段涵盖 39-110 共 72 题，其中只有少数真用该材料）
2. 申论适配：qtype=essay，提取采分点答案，不套用选择题规则
3. 完整元数据：提取 frontmatter 全部字段 + 试卷 sha256（外部传入）
4. 图片白名单：按 sha1 前12位映射，符合 study.QIMG_URL_RE
5. 主题分类：从考点推断 category（政治理论/常识判断/言语理解/数量关系/判断推理/资料分析）

输出行字段对齐 study.question_bank + material 列（v2 新增）:
  qtype, question, options, answer, analysis, difficulty, knowledge_point,
  category, images, material, source_type, source, source_url, ext_id, answer_status
"""
import hashlib
import json
import re
from pathlib import Path

IMG_RE = re.compile(r'!\[[^\]]*\]\(([^)]+)\)')
Q_ANCHOR = re.compile(r'^### 第 (\d+) 题\s*$', re.M)
DETAILS_RE = re.compile(
    r'<details>\s*<summary>\s*第\s*(\d+)\s*题[^<]*</summary>(.*?)</details>', re.S)
MATERIAL_RE = re.compile(r'^#{2,3}\s+材料\s*(\d+)\s*$', re.M)
OPT_RE = re.compile(r'^([A-H])[.、]\s*(.+)$')

# 材料指代/数据引用线索（题干含这些或材料关键词才归属大段材料）
MATERIAL_HINT = re.compile(
    r'上述材料|这段文字|这几段文字|该材料|给定资料|材料中|根据以上|根据上述|材料[一二三四五六1-9]|'
    r'根据资料|资料[一二三四五六1-9]|由图|由图表|如下表|上表|下图|上图|根据这段文字|文中|文中所述')

# 停用词（关键词重合度计算时排除）
STOPWORDS = set('的了是在和与及对为从但有都而或不这那其之以上中以所如被将把等年月'
                '题项个表图数比较下列哪个正确错误选项符合根据以上下列说法').union(
    set('材料文字段落内容给出提供具有进行通过可以需要能够因此但是然后其中'.split()))

CATEGORY_MAP = {
    '政治理论': '常识判断', '常识判断': '常识判断', '法律常识': '常识判断',
    '言语理解与表达': '言语理解', '言语理解': '言语理解', '逻辑填空': '言语理解',
    '数量关系': '数量关系', '数学运算': '数量关系',
    '判断推理': '判断推理', '图形推理': '判断推理', '定义判断': '判断推理',
    '类比推理': '判断推理', '逻辑判断': '判断推理',
    '资料分析': '资料分析', '申论': '申论',
}


def parse_frontmatter(text):
    meta = {}
    m = re.match(r'^---\s*\n(.*?)\n---', text, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ':' in line:
                k, v = line.split(':', 1)
                meta[k.strip()] = v.strip().strip('"')
    return meta


def localize_images(text, img_map=None):
    """图片 md 引用 -> /api/qimg/SHARED/{sha1_12}.png。返回 (文本, [文件名])。"""
    imgs = []

    def repl(m):
        src = m.group(1)
        name = src.split('/')[-1]
        local = (img_map or {}).get(name, name)
        imgs.append(local)
        return f'![图](/api/qimg/SHARED/{local})'

    return IMG_RE.sub(repl, text), imgs


def keywords(text, minlen=2):
    """提取中文关键词（去停用词、去图片标记、按2-4字切）。"""
    text = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', text)
    text = re.sub(r'[|｜\-—：:，,。.、（）()\[\]【】\d%A-Za-z\s]', '', text)
    out = set()
    # 2-gram 覆盖大部分实词
    for i in range(len(text) - 1):
        w = text[i:i + 2]
        if not any(c in STOPWORDS for c in w):
            out.add(w)
    return out


def should_attach_material(stem, material_text, n_in_segment, module=''):
    """判断题目是否真用该材料。
    核心规则：材料题必须属于「资料分析」模块（模块表若能判定）。
    - 模块明确 ≠ 资料分析 -> 绝不归属（如浙江材料2段里的言语/数量/判断题）
    - 模块=资料分析 或 模块未知：
        · 段内题数≤6（标准资料分析组）：归属
        · 段内题数>6：题干需有指代词或关键词重合≥2
    """
    if module and '资料分析' not in module:
        return False
    if n_in_segment <= 6:
        return True
    if MATERIAL_HINT.search(stem):
        return True
    if not material_text:
        return False
    sk = keywords(stem)
    mk = keywords(material_text)
    return len(sk & mk) >= 2


def split_question_block(block):
    """题干区 -> (题干, 选项list)。"""
    lines = block.splitlines()
    stem, options = [], []
    for line in lines:
        stripped = line.strip()
        om = OPT_RE.match(stripped)
        if om and stripped.startswith(tuple('ABCDEFGH')):
            options.append(f'{om.group(1)}. {om.group(2).strip()}')
        else:
            stem.append(line)
    # 申论题干行常被整行 **...** 包裹，逐行去除成对首尾加粗标记
    cleaned = []
    for ln in stem:
        s = ln.strip()
        if s.startswith('**') and s.endswith('**') and s.count('**') == 2:
            ln = s[2:-2]
        cleaned.append(ln)
    return '\n'.join(cleaned).strip(), options


def parse_answer_block(body, is_shenlun=False):
    """解析 <details> 内的答案/解析/考点/来源。
    申论作文范例外文常无 **参考答案** 标记（<summary> 后直接跟范文正文），
    此时取正文全文（剥离尾部 **解析**/**考点**/**来源** 段）作为 answer。"""
    am = re.search(r'\*\*参考答案[^*]*\*\*\s*\n+([^\n]+)', body)
    ans = am.group(1).strip() if am else ''
    pm = re.search(r'\*\*解析\*\*\s*\n+(.*?)(?=\*\*考点\*\*|\*\*来源\*\*|$)', body, re.S)
    analysis = pm.group(1).strip() if pm else ''
    km = re.search(r'\*\*考点\*\*[：:]\s*([^\n]+)', body)
    kp = km.group(1).strip() if km else ''
    sm = re.search(r'\*\*来源\*\*[：:]\s*([^\n]+)', body)
    src = sm.group(1).strip() if sm else ''
    if not ans and is_shenlun:
        # 剥离可能存在的尾部结构化段落，保留范文/作答正文全文
        head = re.split(r'\n\s*\*\*(?:解析|考点|来源)\*\*', body, maxsplit=1)[0]
        head = re.sub(r'^<summary>.*?</summary>\s*', '', head.strip(), flags=re.S)
        ans = head.strip()
    return {'answer': ans, 'analysis': analysis, 'knowledge_point': kp, 'ref_source': src}


def infer_category(subject, kp, source):
    if subject == '申论':
        return '申论'
    for key, cat in CATEGORY_MAP.items():
        if key in (kp or '') or key in (source or ''):
            return cat
    return ''


def parse_module_table(text):
    """解析卷首「题型模块 | 题量 | 题号」表 -> {题号: module}。
    题号形如 `1–20` / `36-65` / `1、2、3`。这是最权威的模块归属来源。"""
    mapping = {}
    # 只看卷首 overview 区（前 3000 字）
    head = text[:3000]
    for line in head.splitlines():
        if not line.strip().startswith('|'):
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells) < 3 or cells[1] in ('题量', '---:') or '合计' in cells[0]:
            continue
        mod = cells[0].replace('**', '')
        rng = cells[2].replace('**', '')
        for m in re.finditer(r'(\d+)\s*[–\-—]\s*(\d+)', rng):
            a, b = int(m.group(1)), int(m.group(2))
            for n in range(a, b + 1):
                mapping[n] = mod
        for m in re.finditer(r'\d+', rng.replace(re.search(r'\d+\s*[–\-—]\s*\d+', rng).group(0), '') if re.search(r'\d+\s*[–\-—]\s*\d+', rng) else rng):
            mapping[int(m.group(0))] = mod
    return mapping


def parse_paper(md_path, img_map=None, paper_sha256=''):
    """解析试卷。img_map: {原始图名: sha1_12图名}。返回 (meta, rows)。"""
    text = Path(md_path).read_text(encoding='utf-8')
    meta = parse_frontmatter(text)
    subject = meta.get('科目', '')
    is_shenlun = subject == '申论'
    module_map = parse_module_table(text)

    # 1. 材料段切分（材料正文截至段内第一题）
    mats = {}       # {材料号: 正文(已本地化图片)}
    mat_ranges = [] # [(start, end, 材料号, 段内题数)]
    mm = list(MATERIAL_RE.finditer(text))
    qas = list(Q_ANCHOR.finditer(text))
    for i, m in enumerate(mm):
        end = mm[i + 1].start() if i + 1 < len(mm) else len(text)
        body = text[m.end():end]
        first_q = re.search(r'^### 第 \d+ 题\s*$', body, re.M)
        if first_q:
            body = body[:first_q.start()]
        body, _ = localize_images(body, img_map)
        mats[int(m.group(1))] = body.strip()
        n_q = sum(1 for q in qas if m.start() <= q.start() < end)
        mat_ranges.append((m.start(), end, int(m.group(1)), n_q))

    # 2. 题目位置 + 答案块
    q_idx = {}
    for i, m in enumerate(qas):
        end = qas[i + 1].start() if i + 1 < len(qas) else len(text)
        q_idx[int(m.group(1))] = (m.end(), end)
    answers = {}
    for m in DETAILS_RE.finditer(text):
        answers[int(m.group(1))] = parse_answer_block(m.group(2), is_shenlun=is_shenlun)

    # 3. 组装行
    rows = []
    for num in sorted(q_idx):
        start, end = q_idx[num]
        block = text[start:end]
        a = answers.get(num, {})
        if not a.get('answer'):
            continue
        stem_area = re.sub(r'<details>.*?</details>', '', block, flags=re.S)
        stem, options = split_question_block(stem_area)
        stem, stem_imgs = localize_images(stem, img_map)

        # 材料归属
        material_text = ''
        if is_shenlun:
            # 申论：题干显式引用「给定资料N」，直接按编号定位（不受段落位置限制）
            ref = re.search(r'给定资料\s*([一二三四五六七八九十\d]+)', stem)
            if ref:
                cn = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
                      '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}
                token = ref.group(1)
                idx = int(token) if token.isdigit() else cn.get(token, 0)
                material_text = mats.get(idx, '')
        else:
            for ms, me, mn, nq in mat_ranges:
                if ms <= start < me:
                    cand = mats.get(mn, '')
                    if should_attach_material(stem, cand, nq, module_map.get(num, '')):
                        material_text = cand
                    break

        analysis, kp = a['analysis'], a['knowledge_point']
        # category 优先取卷首模块表（最权威），其次考点推断
        module_name = module_map.get(num, '')
        category = CATEGORY_MAP.get(module_name, '') if module_name else ''
        if not category:
            category = infer_category(subject, kp, a['ref_source'])
        qtype = 'essay' if is_shenlun else 'choice'
        if is_shenlun:
            # 申论：选项为空，答案为采分点原文（保留换行）
            options = []
        rows.append({
            'qtype': qtype,
            'question': stem,
            'options': options,
            'answer': a['answer'],
            'analysis': analysis,
            'knowledge_point': kp,
            'category': category,
            'images': stem_imgs,
            'material': material_text,
            'images_material': [],  # 材料图已嵌入 material 文本
            'source_type': '公开题库',
            'source': f"{meta.get('考试','')}{meta.get('年份','')}年{meta.get('科目','')}（{meta.get('卷型','')}网友回忆版）第{num}题",
            'source_url': meta.get('来源', ''),
            'ext_id': f"gwyzhenti:{meta.get('源试卷ID','') or paper_sha256[:12]}:{num}",
            'answer_status': 'trusted',
            '_num': num,
            '_meta': {k: meta.get(k, '') for k in ('考试', '地区', '年份', '科目', '卷型', '源试卷ID', '来源')},
            '_paper_sha256': paper_sha256,
        })
    return meta, rows


def stats(rows):
    return {
        'total': len(rows),
        'with_material': sum(1 for r in rows if r['material']),
        'with_images': sum(1 for r in rows if r['images']),
        'essay': sum(1 for r in rows if r['qtype'] == 'essay'),
        'no_answer': sum(1 for r in rows if not r['answer']),
        'no_kp': sum(1 for r in rows if not r['knowledge_point']),
        'no_category': sum(1 for r in rows if not r['category']),
    }


if __name__ == '__main__':
    import sys
    p = sys.argv[1]
    img_map = {}
    if len(sys.argv) > 2:
        img_map = json.loads(Path(sys.argv[2]).read_text())
    meta, rows = parse_paper(p, img_map=img_map)
    print('元数据:', {k: v for k, v in meta.items() if k in ('考试', '地区', '年份', '科目', '卷型', '源试卷ID')})
    print('统计:', stats(rows))
    for r in rows[:2]:
        print(f'题{r["_num"]}: ans={r["answer"][:20]} cat={r["category"]} kp={r["knowledge_point"][:30]} mat={bool(r["material"])} imgs={len(r["images"])}')
