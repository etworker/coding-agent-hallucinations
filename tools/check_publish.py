#!/usr/bin/env python3
"""提交前检查：确认将要入库的文件里没有密钥、个人信息和编译产物。

检查范围：在 git 仓库里时，检查已跟踪和未被忽略的文件；不在 git 仓库里时，检查整个目录。
规则见 tools/publish_rules.json；.private/redact_rules.json 里列出的具体字符串也会检查。

用法：
  python3 tools/check_publish.py
作为 pre-commit 钩子：
  ln -sf ../../tools/check_publish.py .git/hooks/pre-commit

发现问题时退出码为 1。
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
MAX_REPORT = 200


def list_files(cfg):
    try:
        import subprocess
        out = subprocess.run(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                             cwd=ROOT, capture_output=True, check=True).stdout
        return [os.path.join(ROOT, p) for p in out.decode('utf-8').split('\0') if p], 'git'
    except Exception:
        files = []
        skip = set(cfg['skip_dirs'])
        for root, dirs, names in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in skip]
            files += [os.path.join(root, n) for n in names if n != '.DS_Store']
        return files, '整个目录'


def mask(s):
    s = s.strip()
    return s if len(s) <= 8 else s[:4] + '…' + s[-2:]


def main():
    with open(os.path.join(ROOT, 'tools', 'publish_rules.json'), encoding='utf-8') as f:
        cfg = json.load(f)
    chk = cfg['check']
    pats = [(p['name'], re.compile(p['regex'])) for p in chk['patterns']]
    allow = [re.compile(a['regex']) for a in chk.get('allow', [])]
    priv_path = os.path.join(ROOT, cfg['private_rules'])
    if os.path.isfile(priv_path):
        with open(priv_path, encoding='utf-8') as f:
            priv = json.load(f)
        for term in priv.get('forbid', []):
            pats.append(('私有词表', re.compile(re.escape(term), re.I)))
        allow += [re.compile(a['regex']) for a in priv.get('allow', [])]
    else:
        print('提示：没有找到 %s，只按通用规则检查。' % cfg['private_rules'])

    skip_files = {os.path.normpath(os.path.join(ROOT, p)) for p in cfg['skip_files']}
    text_ext = tuple(cfg['text_extensions'])
    bin_ext = tuple(chk['binary_extensions'])
    bad_ext = tuple(chk['forbidden_extensions'])
    max_bytes = chk['max_file_mb'] * 1024 * 1024

    files, scope = list_files(cfg)
    problems = []
    for p in sorted(files):
        if not os.path.isfile(p):
            continue
        rel = os.path.relpath(p, ROOT)
        low = rel.lower()
        if rel.split(os.sep)[0] == '.private':
            problems.append((rel, 0, '私有目录不得入库', ''))
            continue
        if low.endswith(bad_ext):
            problems.append((rel, 0, '禁止入库的文件类型', ''))
            continue
        size = os.path.getsize(p)
        if size > max_bytes:
            problems.append((rel, 0, '文件超过 %d MB' % chk['max_file_mb'], '%.1f MB' % (size / 1048576)))
        if low.endswith(bin_ext) or os.path.normpath(p) in skip_files:
            continue
        with open(p, 'rb') as f:
            data = f.read()
        if not low.endswith(text_ext) and b'\0' in data[:8192]:
            problems.append((rel, 0, '未登记的二进制文件', ''))
            continue
        text = data.decode('utf-8', errors='replace')
        for name, rx in pats:
            for m in rx.finditer(text):
                ls = text.rfind('\n', 0, m.start()) + 1
                le = text.find('\n', m.end())
                whole = text[ls:le if le >= 0 else len(text)]
                if any(a.search(whole) for a in allow):
                    continue
                line = text.count('\n', 0, m.start()) + 1
                problems.append((rel, line, name, mask(m.group(0))))

    print('检查范围：%s，%d 个文件' % (scope, len(files)))
    if not problems:
        print('通过：没有发现问题。')
        return 0
    for rel, line, name, snip in problems[:MAX_REPORT]:
        where = '%s:%d' % (rel, line) if line else rel
        print('  [%s] %s  %s' % (name, where, snip))
    if len(problems) > MAX_REPORT:
        print('  …… 另有 %d 处' % (len(problems) - MAX_REPORT))
    print('未通过：共 %d 处。先运行 tools/redact.py，剩下的手工处理。' % len(problems))
    return 1


if __name__ == '__main__':
    sys.exit(main())
