#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gwy-zhenti 试卷导入器 v2（系统级，容器内运行）。

用法:
  python3 /app/poc/import_gwy_v2.py <试卷md路径> [--download-imgs] [--replace] [--dry-run]

流程:
  1. 解析 md（gwy_md_parser_v2）-> 题目行（含独立 material）
  2. 若 --download-imgs：从 GitHub raw 下载图片 -> sha1前12位重命名 -> /data/qimg/SHARED/
  3. --replace：先删除本卷旧 ext_id 行（重导纠错）；否则 ext_id 幂等跳过
  4. add_questions_batch 入库（内置归一化去重）
  5. 逐卷统计输出

图片路径规则（仓库）: {考试}/{年份}/图片/assets-fenbi-{源试卷ID}/{sha256}.png
图片落盘规则（系统）: /data/qimg/SHARED/{sha1前12位}.png （符合 QIMG_URL_RE）
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, '/app')
from poc import study
from poc.gwy_md_parser_v2 import parse_paper, stats

QIMG_DIR = '/data/qimg/SHARED'
RAW_BASE = 'https://raw.githubusercontent.com/ProfessorZhi/gwy-zhenti/main'
KEY_PREFIX = 'gwyzhenti:'


def urlquote(path):
    from urllib.parse import quote
    return quote(path, safe='/')


def sha1_12(data):
    return hashlib.sha1(data).hexdigest()[:12] + '.png'


def download_images(meta, rows, img_dir=QIMG_DIR, md_path=''):
    """从 md 原文提取原始图片名 -> raw.githubusercontent 下载 -> sha1_12 落盘。
    不依赖 GitHub API（避免 403 rate limit）。"""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    paper_id = meta.get('源试卷ID', '')
    area = meta.get('考试', '')
    year = meta.get('年份', '')
    prefix = os.environ.get('GWY_IMG_PREFIX') or f'{area}/{year}/图片/assets-fenbi-{paper_id}/'
    raw_md = Path(md_path).read_text(encoding='utf-8') if md_path else ''
    orig_names = sorted(set(re.findall(r'!\[[^\]]*\]\(图片/[^)]*/([^/)]+\.(?:png|jpg|jpeg|gif|webp))\)', raw_md)))
    os.makedirs(img_dir, exist_ok=True)

    def fetch_one(orig):
        dl = f'{RAW_BASE}/{urlquote(prefix + orig)}'
        for attempt in range(3):
            try:
                req = urllib.request.Request(dl, headers={'User-Agent': 'gongkao-import'})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    return orig, resp.read()
            except Exception:
                if attempt < 2:
                    time.sleep(1)
        return orig, None

    saved = failed = 0
    mapping = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(fetch_one, orig) for orig in orig_names]
        for fut in as_completed(futures):
            orig, data = fut.result()
            if data is None:
                failed += 1
                continue
            local = sha1_12(data)
            path = os.path.join(img_dir, local)
            if not os.path.exists(path):
                with open(path, 'wb') as f:
                    f.write(data)
                saved += 1
            mapping[orig] = local
    print(f'  图片: 引用{len(orig_names)}张, 新落盘{saved}张, 失败{failed}张')
    # 保存映射供后续重导复用（避免重复下载/GitHub限流）
    mapfile = os.path.join(img_dir, '_imgmap_' + (paper_id or 'unknown') + '.json')
    with open(mapfile, 'w') as f:
        json.dump(mapping, f, ensure_ascii=False, indent=1)
    return mapping


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('md')
    ap.add_argument('--download-imgs', action='store_true')
    ap.add_argument('--repo-path', default='', help='试卷在仓库中的路径（如 国考/2008/行测-统考.md），用于拼图片URL')
    ap.add_argument('--replace', action='store_true', help='先删本卷旧数据再重导')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    # 无「源试卷ID」的卷（尤其申论）：用仓库相对路径生成确定性 ID，保证 ext_id 唯一且重导幂等
    paper_sha = hashlib.sha1((args.repo_path or args.md).encode('utf-8')).hexdigest()
    meta, rows = parse_paper(args.md, paper_sha256=paper_sha)
    st = stats(rows)
    print(f"试卷: {meta.get('考试')}{meta.get('年份')} {meta.get('科目')} {meta.get('卷型')}")
    print(f"解析: {st}")

    if args.dry_run:
        for r in rows[:2]:
            print(f"  题{r['_num']}: ans={r['answer'][:20]} mat={len(r['material'])}字 "
                  f"cat={r['category']} imgs={len(r['images'])}")
        return

    # 图片映射：优先读缓存，缺失时按需下载
    paper_id = meta.get('源试卷ID', '')
    mapfile = os.path.join(QIMG_DIR, '_imgmap_' + (paper_id or 'unknown') + '.json')
    mapping = {}
    if os.path.exists(mapfile):
        try:
            mapping = json.loads(Path(mapfile).read_text())
            print(f'读取图片映射缓存: {len(mapping)} 条')
        except Exception:
            mapping = {}
    if args.download_imgs or not mapping:
        print('下载图片...')
        if args.repo_path:
            d = os.path.dirname(args.repo_path)
            os.environ['GWY_IMG_PREFIX'] = d + '/图片/assets-fenbi-' + paper_id + '/'
        dl_map = download_images(meta, rows, md_path=args.md)
        mapping.update(dl_map or {})
    if mapping:
        meta, rows = parse_paper(args.md, img_map=mapping, paper_sha256=paper_sha)
        print(f'重解析(图映射{len(mapping)}): {stats(rows)}')

    store = study.StudyStore()
    paper_id = meta.get('源试卷ID', '')
    prefix = KEY_PREFIX + (paper_id or 'unknown') + ':'

    with store._connect() as conn:
        if args.replace:
            n = conn.execute("DELETE FROM question_bank WHERE ext_id LIKE ?",
                             (prefix + "%",)).rowcount
            print(f'清理旧数据: {n} 行')
        existing = {r[0] for r in conn.execute(
            "SELECT ext_id FROM question_bank WHERE ext_id LIKE ?", (prefix + "%",)).fetchall()}

    items = []
    for r in rows:
        if r['ext_id'] in existing:
            continue
        items.append({
            'qtype': r['qtype'], 'question': r['question'], 'options': r['options'],
            'answer': r['answer'], 'analysis': r['analysis'],
            'difficulty': 3, 'knowledge_point': r['knowledge_point'],
            'category': r['category'],
            'images': ['/api/qimg/SHARED/' + n for n in r['images']],
            'material': r['material'], 'source_type': r['source_type'],
            'source': r['source'], 'source_url': r['source_url'],
            'ext_id': r['ext_id'], 'answer_status': r['answer_status'],
        })

    print(f'待导入 {len(items)} 题 (幂等跳过 {len(rows) - len(items)})')
    if not items:
        return
    res = store.add_questions_batch('SHARED', items, sensitive_check=False)
    print('入库:', res)

    with store._connect() as conn:
        n = conn.execute("SELECT COUNT(*) FROM question_bank WHERE ext_id LIKE ?",
                         (prefix + "%",)).fetchone()[0]
        nm = conn.execute("SELECT COUNT(*) FROM question_bank WHERE ext_id LIKE ? AND material!=''",
                          (prefix + "%",)).fetchone()[0]
        ni = conn.execute("SELECT COUNT(*) FROM question_bank WHERE ext_id LIKE ? AND images!=''",
                          (prefix + "%",)).fetchone()[0]
    print(f'卷计: 总{n} 带材料{nm} 带图{ni}')


if __name__ == '__main__':
    main()
