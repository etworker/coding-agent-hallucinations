#!/usr/bin/env python3
"""对仓库里的文本文件做脱敏，原地改写。

规则来自两处：
  tools/publish_rules.json      通用规则（入库）
  .private/redact_rules.json    用户名、真名、用户 ID 等具体字符串（不入库）

用法：
  python3 tools/redact.py                 处理整个仓库
  python3 tools/redact.py 某个事件目录     只处理指定目录或文件
  python3 tools/redact.py --dry-run       只统计，不改文件

可以反复运行，结果不变。改完再运行 tools/check_publish.py。
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def load_rules():
    with open(os.path.join(ROOT, 'tools', 'publish_rules.json'), encoding='utf-8') as f:
        cfg = json.load(f)
    private = {}
    p = os.path.join(ROOT, cfg['private_rules'])
    if os.path.isfile(p):
        with open(p, encoding='utf-8') as f:
            private = json.load(f)
    else:
        print('提示：没有找到 %s，只按通用规则处理。' % cfg['private_rules'])
    subs = []
    for r in private.get('replace', []):
        if 'literal' in r:
            subs.append((re.compile(re.escape(r['literal']), re.I), r['repl']))
        else:
            subs.append((re.compile(r['regex']), r['repl']))
    for r in cfg['redact']['replace']:
        subs.append((re.compile(r['regex']), r['repl']))
    blocks = [(re.compile(b['start']), re.compile(b['end']), b['placeholder']) for b in cfg['redact']['blocks']]
    return cfg, subs, blocks


def redact_blocks(text, blocks):
    lines = text.split('\n')
    out = []
    i = 0
    n = 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        hit = next((b for b in blocks if b[0].search(line)), None)
        if hit is None:
            i += 1
            continue
        start_re, end_re, placeholder = hit
        j = i + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        if j < len(lines) and lines[j].strip() == placeholder:
            i += 1
            continue
        k = i + 1
        while k < len(lines) and not end_re.search(lines[k]):
            k += 1
        if k >= len(lines):
            i += 1
            continue
        out += ['', placeholder, '']
        n += 1
        i = k
    return '\n'.join(out), n


def iter_files(cfg, targets):
    skip_dirs = set(cfg['skip_dirs'])
    skip_files = {os.path.normpath(os.path.join(ROOT, p)) for p in cfg['skip_files']}
    exts = tuple(cfg['text_extensions'])
    for t in targets:
        t = os.path.abspath(t)
        walk = [(os.path.dirname(t), [], [os.path.basename(t)])] if os.path.isfile(t) else os.walk(t)
        for root, dirs, files in walk:
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            for name in files:
                p = os.path.normpath(os.path.join(root, name))
                if p in skip_files or not name.lower().endswith(exts):
                    continue
                yield p


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    dry = '--dry-run' in sys.argv
    cfg, subs, blocks = load_rules()
    total = 0
    for p in iter_files(cfg, args or [ROOT]):
        with open(p, encoding='utf-8', errors='surrogateescape') as f:
            text = f.read()
        new = text
        count = 0
        for rx, repl in subs:
            new, c = rx.subn(repl.replace('\\', '\\\\'), new)
            count += c
        new, c = redact_blocks(new, blocks)
        count += c
        if new != text:
            total += count
            print('%6d 处  %s' % (count, os.path.relpath(p, ROOT)))
            if not dry:
                with open(p, 'w', encoding='utf-8', errors='surrogateescape', newline='') as f:
                    f.write(new)
    print('合计 %d 处%s' % (total, '（未写入）' if dry else ''))


if __name__ == '__main__':
    main()
