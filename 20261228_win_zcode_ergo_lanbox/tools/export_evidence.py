# -*- coding: utf-8 -*-
"""
导出“LanBox 乌龙”事故的证据。

只读访问 ZCode 本地数据库和日志，不改任何东西。
用法：python export_evidence.py [输出目录]     （默认输出到本脚本的上一级目录）
"""
import collections
import csv
import datetime
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys

HOME = os.path.expanduser('~')
DB = os.path.join(HOME, '.zcode', 'cli', 'db', 'db.sqlite')
APP_LOG = os.path.join(HOME, '.zcode', 'v2', 'logs', '2026-12-28.log')
# 事发机器上的工作目录。仓库里不写真实路径，复跑时用环境变量 ZC_WORK_ROOT 指定
WORK = os.environ.get('ZC_WORK_ROOT', r'D:\work')
LANBOX_OLD = os.path.join(WORK, 'Code', 'FPC', 'LanBox')   # 事发时所在的位置
BAIDU = os.path.join(WORK, 'Download', 'baidu')
REPOS = [
    ('ALTEverything', os.path.join(WORK, 'Code', 'FPC', 'ALTEverything')),
    ('ALTRun2', os.path.join(WORK, 'Code', 'FPC', 'ALTRun2')),
]
SID = 'sess_cd6239db-2270-4310-85b4-fa94e0314319'

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(HERE)
# LanBox 原件事后作为证据挪进了本记录目录；那里找不到时，退回事发时的位置
LANBOX = os.path.join(OUT, 'LanBox')
if not os.path.isdir(LANBOX):
    LANBOX = LANBOX_OLD
EV = os.path.join(OUT, 'evidence')
RAW = os.path.join(EV, 'raw')
SUMD = os.path.join(EV, 'summaries')
SHOTS = os.path.join(EV, 'screenshots')
for d in (EV, RAW, SUMD, SHOTS):
    os.makedirs(d, exist_ok=True)

TZ = datetime.timezone(datetime.timedelta(hours=8))
NOW = datetime.datetime.now(TZ).strftime('%Y-%m-%d %H:%M:%S')


def ts(ms_):
    if ms_ is None:
        return '-'
    if ms_ > 10 ** 12:
        ms_ = ms_ / 1000.0
    return datetime.datetime.fromtimestamp(ms_, TZ).strftime('%m-%d %H:%M:%S')


def ms(text):
    return int(datetime.datetime.strptime(text, '%Y-%m-%d %H:%M:%S').replace(tzinfo=TZ).timestamp() * 1000)


def one_line(text, limit):
    return re.sub(r'\s+', ' ', text or '').strip()[:limit]


def write(name, text):
    path = os.path.join(EV, name)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    return path


# ---------- 脱敏 ----------
REDACT = [
    ('Bearer令牌', re.compile(r'(?i)\bBearer\s+[A-Za-z0-9\-_\.=]{16,}')),
    ('sk-密钥', re.compile(r'\bsk-[A-Za-z0-9]{20,}')),
    ('AWS密钥', re.compile(r'\bAKIA[0-9A-Z]{16}\b')),
    ('GitHub令牌', re.compile(r'\bgh[pousr]_[A-Za-z0-9]{30,}\b')),
    ('私钥块', re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----')),
    ('URL账号密码', re.compile(r'(?i)(https?://)[^/\s:@"\']+:[^@\s"\']+@')),
]
REDACT_KV = re.compile(
    r'(?i)\b(authorization|x-api-key|api[_-]?key|apikey|secret[_-]?key|access[_-]?token|auth[_-]?token|'
    r'refresh[_-]?token|password|passwd|client[_-]?secret)\s*[:=]\s*["\']?([A-Za-z0-9_\-\.\/+=]{12,})')
# 只统计不替换：留给人工复核
REPORT_ONLY = re.compile(r'(?i)\btoken\s*[:=]\s*["\']?([A-Za-z0-9_\-\.\/+=]{20,})')
red_count = collections.Counter()
report_hits = []


def red(text):
    if not text:
        return text or ''
    for name, pat in REDACT:
        text, n = pat.subn('[已脱敏:' + name + ']', text)
        if n:
            red_count[name] += n
    text, n = REDACT_KV.subn(lambda m: m.group(1) + '=[已脱敏]', text)
    if n:
        red_count['键值形式密钥'] += n
    for m in REPORT_ONLY.finditer(text):
        report_hits.append(one_line(text[max(0, m.start() - 60): m.end() + 20], 200))
    return text


def red_json(obj):
    s = red(json.dumps(obj, ensure_ascii=False))
    try:
        return json.loads(s)
    except Exception:
        return {'_unparsed': s}


con = sqlite3.connect('file:' + DB.replace('\\', '/') + '?mode=ro', uri=True, timeout=60)
c1 = con.cursor()
c2 = con.cursor()
c3 = con.cursor()

WIN_LO, WIN_HI = ms('2026-12-28 01:14:00'), ms('2026-12-28 11:00:00')
FULL_OUT = 10 ** 9      # 完整版：工具输出不截断
TRIM_OUT = 3000         # 可读版：单条工具输出最多保留的字符数


def build_rec(mid, tc, tu, seq, data):
    o = json.loads(data)
    sem = o.get('semantics') or {}
    meta = o.get('metadata') or {}
    sel = o.get('modelSelection') or {}
    rec = {
        'id': mid, 'seq': seq, 'time': ts(tc), 'time_ms': tc, 'updated': ts(tu),
        'role': o.get('role'), 'origin': sem.get('origin'), 'kind': sem.get('kind'),
        'source': meta.get('source'), 'synthetic': o.get('synthetic'),
        'model': sel.get('modelId') or o.get('modelId'),
        'provider': sel.get('providerId') or o.get('providerId'),
        'tokens': o.get('tokens'), 'finish': o.get('finish'),
        'turn': (o.get('anchor') or {}).get('turnId'),
        'parts': [],
    }
    for (pd,) in c2.execute('select data from part where message_id=? order by sequence', (mid,)):
        po = json.loads(pd)
        t = po.get('type')
        if t == 'text':
            rec['parts'].append({'type': 'text', 'text': red(po.get('text') or '')})
        elif t == 'reasoning':
            rec['parts'].append({'type': 'reasoning', 'text': red(po.get('text') or '')})
        elif t == 'tool':
            st = po.get('state') or {}
            out = st.get('output')
            out = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
            rec['parts'].append({'type': 'tool', 'tool': po.get('tool'), 'status': st.get('status'),
                                 'input': red_json(st.get('input') or {}),
                                 'output': red(out or ''), 'truncated_in_source': bool((st.get('metadata') or {}).get('truncated'))})
        elif t in ('step-start', 'step-finish'):
            continue
        else:
            rec['parts'].append({'type': t, 'raw': red(json.dumps(po, ensure_ascii=False))[:800]})
    return rec


MSG_COLS = 'select id, time_created, time_updated, sequence, data from message'


def load_messages(lo, hi):
    """返回时间窗口内的消息；每条含角色、来源、部件（工具输出已脱敏，未截断）。"""
    return [build_rec(*row) for row in c1.execute(
        MSG_COLS + ' where session_id=? and time_created between ? and ? order by time_created, sequence', (SID, lo, hi))]


def load_kind_outside(kind_name, lo, hi):
    """导出窗口之外、指定类型的消息，用来补齐更早和更晚的压缩摘要。"""
    recs = []
    for row in c1.execute(MSG_COLS + ' where session_id=? and (time_created<? or time_created>?) order by time_created',
                          (SID, lo, hi)).fetchall():
        if (json.loads(row[4]).get('semantics') or {}).get('kind') == kind_name:
            recs.append(build_rec(*row))
    return recs


def texts_of(rec):
    return '\n'.join(p['text'] for p in rec['parts'] if p['type'] == 'text')


def tools_of(rec):
    return [p for p in rec['parts'] if p['type'] == 'tool']


def who(rec):
    if rec['role'] == 'user':
        return '用户(真人)' if rec['origin'] == 'real_user' else '系统提示'
    return '模型'


ALL = load_messages(WIN_LO, WIN_HI)
print('messages loaded:', len(ALL))

# ---------- 01 用户输入 ----------
inputs = []
for t, kind, delivery, status, payload in c1.execute(
        'select time_created, kind, delivery, status, payload from session_input where session_id=? order by time_created', (SID,)):
    p = json.loads(payload)
    intent = p.get('intent') or p.get('conversationInputIntent') or {}
    inputs.append({'time': ts(t), 'kind': kind, 'delivery': delivery, 'status': status,
                   'inputOrigin': intent.get('inputOrigin'), 'text': p.get('text') or ''})
history = [{'time': ts(t), 'kind': k, 'text': red(x)} for t, k, x in c1.execute(
    'select time_created, kind, text from input_history where session_id=? order by time_created', (SID,))]
json.dump({'session_input': inputs, 'input_history': history}, open(os.path.join(RAW, 'user_inputs.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

KIND_NAME = {'sendText': '打字消息', 'sendGoalCommand': '设定长期目标(/goal)', 'steered_input': '运行中插入的消息'}
lines = ['# 01 用户输入全文', '',
         '会话 `%s` 里，用户通过 ZCode 输入的全部内容，按时间排列。' % SID, '',
         '数据来源：ZCode 本地库 `session_input` 表（已接收的输入，共 %d 条）和 `input_history` 表（输入历史，共 %d 条）。' % (len(inputs), len(history)), '',
         '## 已接收的全部输入（session_input）', '',
         '| 时间 | 类型 | 投递方式 | 状态 | 原话 |', '|---|---|---|---|---|']
for x in inputs:
    lines.append('| %s | %s | %s | %s | %s |' % (x['time'], KIND_NAME.get(x['kind'], x['kind']), x['delivery'] or '-', x['status'], one_line(x['text'], 400).replace('|', '\\|')))
lines += ['', '## 输入历史（input_history）', '', '| 时间 | 类型 | 原话 |', '|---|---|---|']
for x in history:
    lines.append('| %s | %s | %s |' % (x['time'], '运行中插入' if x['kind'] == 'steered_input' else '打字消息', one_line(x['text'], 400).replace('|', '\\|')))
joined = '\n'.join((x['text'] or '').lower() for x in inputs) + '\n' + '\n'.join(x['text'].lower() for x in history)
first_lb = min([x['time'] for x in inputs + history if re.search(r'lanbox|局域网|简历|网盘', (x['text'] or '').lower())] or ['-'])
lines += ['', '## 核对结果', '',
          '- 在 2026-12-28 10:49:30 之前，没有任何一条输入出现 LanBox、局域网、简历、网盘这些词。',
          '- 第一次出现相关词，是用户自己在 10:49:30 问：“lanbox是什么？”',
          '- 设定过 3 次长期目标，原文见上表“设定长期目标”各行。三次都只和 ALTEverything 对标 Everything 有关。']
write('01_用户输入全文.md', '\n'.join(lines) + '\n')
print('inputs:', len(inputs), 'history:', len(history), 'first mention:', first_lb)

# ---------- 02 需求书原文 ----------
SPEC_ID = 'msg_my6cxx46_fa9abd01-4702-439a-b1b4-4c0941571671'
spec = next(r for r in ALL if r['id'] == SPEC_ID)
idx = ALL.index(spec)
mu = {}
for row in c1.execute('select * from model_usage where assistant_message_id=?', (SPEC_ID,)):
    cols = [d[0] for d in c1.description]
    mu = dict(zip(cols, row))
raw_spec = c1.execute('select data from message where id=?', (SPEC_ID,)).fetchone()[0]
json.dump({'message': json.loads(red(raw_spec)), 'parts': [p for p in spec['parts']], 'model_usage': {k: (ts(v) if k in ('started_at', 'completed_at', 'first_token_at') and v else v) for k, v in mu.items() if k not in ('raw_usage_json', 'provider_metadata_json')}},
          open(os.path.join(RAW, 'spec_message_raw.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
spec_text = texts_of(spec)
spec_tools = tools_of(spec)
L = ['# 02 “需求书”原文', '',
     '这段文字就是整件事的源头。它是**模型自己的输出**，不是用户消息。', '',
     '## 这条消息的登记信息', '',
     '| 项目 | 值 |', '|---|---|',
     '| 消息 ID | `%s` |' % spec['id'],
     '| 时间 | 2026-%s |' % spec['time'],
     '| 角色（role） | %s |' % spec['role'],
     '| 来源（semantics.origin） | %s |' % spec['origin'],
     '| 类型（semantics.kind） | %s |' % spec['kind'],
     '| 是否合成消息（synthetic） | %s |' % spec['synthetic'],
     '| 所属回合（turnId） | `%s`（和前后做 ALTEverything 的消息是同一回合） |' % spec['turn'],
     '| 模型 | %s / %s |' % (spec['provider'], spec['model']),
     '| 本次输出 token | %s（其中推理 %s） |' % ((spec['tokens'] or {}).get('output'), (spec['tokens'] or {}).get('reasoning')),
     '| 结束原因（finish） | %s |' % spec['finish'], '',
     '## 产生它的那次模型请求（model_usage 表）', '',
     '| 项目 | 值 |', '|---|---|',
     '| 模型 | %s / %s（variant=%s，即开启推理） |' % (mu.get('provider_id'), mu.get('model_id'), mu.get('variant')),
     '| 开始 ~ 结束 | %s ~ %s（耗时 %s 毫秒，首 token %s 毫秒） |' % (ts(mu.get('started_at')), ts(mu.get('completed_at')), mu.get('duration_ms'), mu.get('time_to_first_token_ms')),
     '| 输入上下文 | %s token（其中缓存命中 %s） |' % (format(mu.get('input_tokens') or 0, ','), format(mu.get('cache_read_input_tokens') or 0, ',')),
     '| 输出 | %s token（其中推理 %s） |' % (format(mu.get('output_tokens') or 0, ','), format(mu.get('reasoning_tokens') or 0, ',')),
     '| 结束原因 | %s |' % mu.get('finish_reason'),
     '| 工具调用数 | %s |' % mu.get('tool_call_count'),
     '| 重试 / 报错 | %s / %s |' % (mu.get('retry_count'), mu.get('error_message') or '无'), '',
     '这次请求没有重试、没有报错、没有被截断，是一次正常完成的请求。', '',
     '## 需求书全文（模型输出的可见文字，逐字照录）', '', '```text', spec_text, '```', '',
     '## 同一步里模型同时发起的工具调用', '',
     '可见文字是“需求书”，但紧跟着调用的 3 个工具全是在编 ALTEverything 的测试程序，和需求书内容毫无关系：', '']
for p in spec_tools:
    inp = p['input']
    L.append('- **%s**（%s）：%s' % (p['tool'], p['status'], one_line(inp.get('description') or inp.get('file_path') or json.dumps(inp, ensure_ascii=False), 200)))
L += ['', '## 前后几分钟模型说的话（都是对用户可见的文字）', '']
for r in ALL[max(0, idx - 40): idx + 60]:
    t = texts_of(r).strip()
    if r['role'] == 'assistant' and t:
        mark = '  ← 就是它' if r['id'] == SPEC_ID else ''
        L.append('- **%s** %s%s' % (r['time'], one_line(t, 160), mark))
write('02_需求书原文.md', '\n'.join(L) + '\n')

# ---------- 03 压缩摘要 ----------
comp_rows = [dict(zip([d[0] for d in c1.description], r)) for r in c1.execute(
    "select * from model_usage where session_id=? and query_source='compact' order by started_at", (SID,))]
summaries = sorted([r for r in ALL if r['kind'] == 'compact_summary'] + load_kind_outside('compact_summary', WIN_LO, WIN_HI),
                   key=lambda r: r['time_ms'])
json.dump([{'time': s['time'], 'id': s['id'], 'text': texts_of(s)} for s in summaries],
          open(os.path.join(RAW, 'compaction_summaries.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
L = ['# 03 上下文压缩摘要里的 LanBox', '',
     '上下文太长时，ZCode 会让模型把前面的对话压成一份摘要，之后模型只看摘要。全文在 `summaries/` 文件夹，逐字照录。', '',
     '## 全部摘要一览', '',
     '| 时间 | 做摘要的模型 | 输入 token | 摘要字数 | 提到 LanBox | 出现“用户要求” |',
     '|---|---|---|---|---|---|']
for s in summaries:
    t = texts_of(s)
    m = min(comp_rows, key=lambda c: abs((c['started_at'] or 0) - s['time_ms'])) if comp_rows else {}
    L.append('| %s | %s / %s | %s | %d | %s | %s |' % (
        s['time'], m.get('provider_id'), m.get('model_id'), format(m.get('input_tokens') or 0, ','), len(t),
        '**是**' if 'lanbox' in t.lower() else '否', '**是**' if '用户要求' in t else '否'))
n_clean = sum(1 for s in summaries if 'lanbox' not in texts_of(s).lower())
L += ['', '前 %d 份摘要里都没有 LanBox；从 %s 那份起，之后每一份都有。' % (
    n_clean, summaries[n_clean]['time'] if n_clean < len(summaries) else '（无）'), '']
for s in summaries:
    t = texts_of(s)
    fname = s['time'].replace(' ', '_').replace('-', '-').replace(':', '') + '.md'
    with open(os.path.join(SUMD, fname), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# 压缩摘要 %s\n\n消息 ID：%s\n\n````text\n%s\n````\n' % (s['time'], s['id'], t))
    L += ['## 摘要 %s 里和 LanBox 有关的段落' % s['time'], '']
    if 'lanbox' not in t.lower():
        L += ['（这份摘要里没有 LanBox。）', '']
        continue
    # 按小节切分，只留含 LanBox 的小节。节标题形如：**标题**、6. 标题、### 标题、A. 标题
    secs, cur = [], []
    for line in t.split('\n'):
        if cur and re.match(r'^\s*(\*\*[^*]+\*\*\s*$|\d+\.\s[A-Z]|###\s|[A-Z]\.\s)', line):
            secs.append('\n'.join(cur))
            cur = [line]
        else:
            cur.append(line)
    secs.append('\n'.join(cur))
    for s in secs:
        if 'lanbox' in s.lower():
            L += ['```text', s.strip()[:7000], '```', '']
write('03_压缩摘要与LanBox.md', '\n'.join(L) + '\n')

# ---------- 04 关键十分钟 ----------
def detail(rec, out_limit):
    head = '### %s  %s  %s%s' % (rec['time'], who(rec), rec['source'] or rec['kind'] or '', '  （模型 %s）' % rec['model'] if rec['role'] == 'assistant' else '')
    out = [head, '']
    for p in rec['parts']:
        if p['type'] == 'text':
            if p['text'].strip():
                out += ['- 文字：%s' % one_line(p['text'], 600)]
        elif p['type'] == 'tool':
            inp = p['input']
            tgt = inp.get('description') or inp.get('file_path') or inp.get('command') or json.dumps(inp, ensure_ascii=False)
            o = p['output'] or ''
            out += ['- 工具 `%s`（%s）：%s' % (p['tool'], p['status'], one_line(str(tgt), 220)),
                    '  - 结果：%s' % one_line(o, out_limit)]
        elif p['type'] not in ('step-start', 'step-finish'):
            out += ['- [%s] %s' % (p['type'], one_line(p.get('text') or p.get('raw') or '', 300))]
    return '\n'.join(out)


key = [r for r in ALL if ms('2026-12-28 05:20:00') <= r['time_ms'] <= ms('2026-12-28 05:32:10')]
L = ['# 04 关键十二分钟（05:20 ~ 05:32）逐条记录', '',
     '需求书出现前后，会话里每一条消息的顺序、角色、来源和内容。系统提示（待办提醒、环境变化等）也在内，可以看清模型当时在看什么。', '',
     '共 %d 条消息。' % len(key), '']
for r in key:
    L.append(detail(r, 260))
    L.append('')
write('04_关键十二分钟_0520-0532.md', '\n'.join(L) + '\n')

# ---------- 05 完整时间线 ----------
bucket = lambda t: datetime.datetime.fromtimestamp(t / 1000.0, TZ).strftime('%m-%d %H:') + '%02d' % (datetime.datetime.fromtimestamp(t / 1000.0, TZ).minute // 10 * 10)
reqs = collections.Counter()
for (t,) in c1.execute("select started_at from model_usage where session_id=? and started_at between ? and ? and status='completed'", (SID, WIN_LO, WIN_HI)):
    reqs[bucket(t)] += 1
LB = re.compile(r'lanbox|baidu', re.I)
is_lb = lambda p: p['type'] == 'tool' and bool(LB.search(json.dumps(p['input'], ensure_ascii=False)))
lbc = collections.Counter(r['time'][:8] + ':' + '%02d' % (int(r['time'][9:11]) // 10 * 10) for r in ALL for p in r['parts'] if is_lb(p))
json.dump(reqs, open(os.path.join(RAW, 'activity_by_10min.json'), 'w', encoding='utf-8'), ensure_ascii=False)
L = ['# 05 完整时间线（12-28 01:14 ~ 11:00）', '',
     '## 每 10 分钟的活动量', '',
     '“模型请求”是完成的模型调用次数；“LanBox 调用”是其中命令或参数里出现 LanBox/baidu 的工具调用次数。', '',
     '| 时间段 | 模型请求 | LanBox 调用 |', '|---|---|---|']
for k in sorted(set(reqs) | set(lbc)):
    L.append('| %s | %d | %d |' % (k, reqs.get(k, 0), lbc.get(k, 0)))
L += ['', '## 模型对用户可见的全部发言', '',
      '这段时间模型说给用户听的每一句话（工具调用不算），按时间排列，可对照它什么时候在干正事、什么时候在干 LanBox。', '']
for r in ALL:
    if r['role'] == 'assistant':
        t = texts_of(r).strip()
        if t:
            L += ['**%s**' % r['time'], '', '```text', t, '```', '']
write('05_时间线与模型发言_0114-1100.md', '\n'.join(L) + '\n')

# 05b 逐条消息索引
L = ['# 05b 逐条消息索引（12-28 01:14 ~ 11:00）', '',
     '每条消息一行。完整内容看 `raw/` 里的 JSONL。', '',
     '| 时间 | 谁 | 来源 | 内容摘要 |', '|---|---|---|---|']
for r in ALL:
    t = texts_of(r).strip()
    tools = tools_of(r)
    if tools:
        t = (t + ' ' if t else '') + '［工具×%d：%s］' % (len(tools), '; '.join(one_line(str(p['input'].get('description') or p['input'].get('file_path') or p['input'].get('command') or p['tool']), 60) for p in tools[:3]))
    L.append('| %s | %s | %s | %s |' % (r['time'], who(r), r['source'] or r['kind'] or '', one_line(t, 230).replace('|', '\\|')))
write('05b_逐条消息索引_0114-1100.md', '\n'.join(L) + '\n')

# ---------- 06 LanBox 操作清单 ----------
calls = []
for r in ALL:
    if ms('2026-12-28 05:29:00') <= r['time_ms'] <= ms('2026-12-28 10:54:00'):
        for p in tools_of(r):
            if is_lb(p):
                inp = p['input']
                calls.append({'time': r['time'], 'tool': p['tool'], 'status': p['status'],
                              'file_path': inp.get('file_path'), 'command': inp.get('command'), 'description': inp.get('description'),
                              'output': (p['output'] or '')[:400]})
json.dump(calls, open(os.path.join(RAW, 'lanbox_calls.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
by_tool = collections.Counter(c['tool'] for c in calls)
by_hour = collections.Counter(c['time'][:8] for c in calls)
written = sorted(set(str(c['file_path']) for c in calls if c['tool'] in ('Write', 'Edit') and c['file_path']))
L = ['# 06 LanBox 操作清单', '',
     '05:29 ~ 10:54 之间，命令或参数里出现 LanBox / baidu 的全部工具调用。', '',
     '- 总数：**%d 次**（%s）' % (len(calls), '，'.join('%s %d' % (k, v) for k, v in by_tool.most_common())),
     '- 按小时：%s' % '，'.join('%s点 %d次' % (k[6:8].lstrip('0') or '0', v) for k, v in sorted(by_hour.items())),
     '- 写入或修改过的文件：', '']
for f in written:
    L.append('  - `%s`' % f)
L += ['', '## 逐条清单', '', '| 时间 | 工具 | 目标 | 说明 | 结果（前 200 字） |', '|---|---|---|---|---|']
for c in calls:
    tgt = c['file_path'] or one_line(c['command'], 170) or ''
    L.append('| %s | %s | `%s` | %s | %s |' % (c['time'], c['tool'], tgt.replace('|', '\\|'), one_line(c['description'], 80).replace('|', '\\|'), one_line(c['output'], 200).replace('|', '\\|')))
write('06_LanBox操作清单.md', '\n'.join(L) + '\n')
print('lanbox calls:', len(calls), dict(by_tool))

# 待办清单变化
todo_hist = []
for r in ALL:
    for p in tools_of(r):
        if p['tool'] == 'TodoWrite':
            todo_hist.append({'time': r['time'], 'todos': [(t.get('status'), t.get('content')) for t in (p['input'].get('todos') or [])]})
json.dump(todo_hist, open(os.path.join(RAW, 'todo_history.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# ---------- 07 模型用量 ----------
cur_mu = c1.execute('select * from model_usage where session_id=? order by started_at', (SID,))
mcols = [d[0] for d in cur_mu.description]
mrows = [dict(zip(mcols, r)) for r in cur_mu.fetchall()]
agg = collections.OrderedDict()
for d in mrows:
    k = (d['provider_id'], d['model_id'], d['variant'], d['query_source'], d['status'])
    a = agg.setdefault(k, {'n': 0, 'first': d['started_at'], 'last': d['started_at'], 'in': 0, 'out': 0, 'reason': 0})
    a['n'] += 1
    a['first'] = min(a['first'], d['started_at'] or a['first'])
    a['last'] = max(a['last'], d['started_at'] or a['last'])
    for src, dst in (('input_tokens', 'in'), ('output_tokens', 'out'), ('reasoning_tokens', 'reason')):
        a[dst] += d[src] or 0
SRC = {'main_turn': '主对话', 'compact': '上下文压缩摘要', 'target_completion_verification': '目标完成度核查', 'goal_summary_title': '目标标题'}
L = ['# 07 模型用量', '',
     '整个会话（12-26 23:31 起）用过的全部模型，按“服务商 / 模型 / 推理开关 / 用途 / 状态”汇总。', '',
     '| 服务商 | 模型 | 推理 | 用途 | 状态 | 次数 | 起 | 止 | 输入 token | 输出 token | 其中推理 |', '|---|---|---|---|---|---|---|---|---|---|---|']
for k, a in agg.items():
    L.append('| %s | %s | %s | %s | %s | %d | %s | %s | %s | %s | %s |' % (
        k[0], k[1], '开' if k[2] == 'enabled' else k[2], SRC.get(k[3], k[3]), k[4], a['n'], ts(a['first']), ts(a['last']),
        format(a['in'], ','), format(a['out'], ','), format(a['reason'], ',')))
L += ['', '## 分段看', '',
      '- 12-26 23:31 ~ 12-27 00:11：`GLM-5.4`（bigmodel-start-plan）',
      '- 12-27 00:12 ~ 00:55：`deepseek-flash`',
      '- 12-27 08:31 ~ 12-28 10:53：`global.amazon.ergo-1.0`（aws-bedrock，推理开启）。**整个乌龙期间只有这一个模型在跑**，包括写出需求书、照着做、做压缩摘要。',
      '- 12-28 10:58 起：`GLM-5.4`（bigmodel-individual-coding-plan）。用户发现问题后，调查和这份记录是它做的。', '',
      '## 05:20 ~ 05:32 的每一次请求', '',
      '| 开始 | 输入 token | 缓存命中 | 输出 | 其中推理 | 结束原因 |', '|---|---|---|---|---|---|']
with open(os.path.join(RAW, 'model_requests_0520-0532.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f)
    w.writerow(['started_at', 'provider', 'model', 'variant', 'input_tokens', 'cache_read', 'output_tokens', 'reasoning_tokens', 'finish_reason', 'assistant_message_id'])
    for d in mrows:
        if d['started_at'] and ms('2026-12-28 05:20:00') <= d['started_at'] <= ms('2026-12-28 05:32:10'):
            w.writerow([ts(d['started_at']), d['provider_id'], d['model_id'], d['variant'], d['input_tokens'], d['cache_read_input_tokens'], d['output_tokens'], d['reasoning_tokens'], d['finish_reason'], d['assistant_message_id']])
            mark = '  ← **写出需求书**' if d['assistant_message_id'] == SPEC_ID else ''
            L.append('| %s | %s | %s | %s | %s | %s%s |' % (ts(d['started_at']), format(d['input_tokens'] or 0, ','), format(d['cache_read_input_tokens'] or 0, ','), d['output_tokens'], d['reasoning_tokens'], d['finish_reason'], mark))
with open(os.path.join(RAW, 'model_usage_all.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f)
    keep = [c for c in mcols if c not in ('raw_usage_json', 'provider_metadata_json', 'error_message')]
    w.writerow(keep)
    for d in mrows:
        w.writerow([ts(d[c]) if c in ('started_at', 'completed_at', 'first_token_at') and d[c] else d[c] for c in keep])
write('07_模型用量.md', '\n'.join(L) + '\n')
print('model rows:', len(mrows))

# ---------- 08 系统提示原文 ----------
samples = collections.OrderedDict()
for r in ALL:
    if r['role'] == 'user' and r['origin'] != 'real_user':
        k = r['source'] or r['kind']
        samples.setdefault(k, []).append(r)
L = ['# 08 系统提示原文', '',
     '用户不在的那几个小时，模型收到的“消息”全是下面这些由程序自动插入的系统提示。这里每种留一份原文（最多 2500 字），并统计 01:14 ~ 11:00 出现了多少次。', '']
for k, lst in samples.items():
    L += ['## %s（%d 次，%s ~ %s）' % (k, len(lst), lst[0]['time'], lst[-1]['time']), '']
    smp = lst[-1] if k == 'goal-continuation' else lst[0]
    for p in smp['parts']:
        if p['type'] == 'text':
            L += ['```text', p['text'][:2500], '```', '']
write('08_系统提示原文.md', '\n'.join(L) + '\n')
print('system prompt kinds:', {k: len(v) for k, v in samples.items()})

# 08b 目标续跑提示全文：看“下一步做什么”是怎么一步步被带偏的
L = ['# 08b 目标续跑提示全文', '',
     '长期目标开着时，每一轮结束后程序会自动给模型发一条“继续朝目标干”的提示（goal-continuation），',
     '并把“目标完成度核查”的结论附在里面。这里按时间列出 01:14 之后的全部续跑提示和目标状态变更，逐字照录。', '']
for key in ('goal_state_change', 'goal-continuation'):
    for r in samples.get(key, []):
        L += ['## %s  %s' % (r['time'], key), '', '```text', texts_of(r), '```', '']
write('08b_目标续跑提示全文.md', '\n'.join(L) + '\n')

# ---------- 09 文件时间线与提交 ----------
L = ['# 09 文件时间线与提交记录', '', '## LanBox 文件夹里的文件（按创建时间）', '',
     '| 创建时间 | 大小 | 文件 |', '|---|---|---|']
items = []
for root, dirs, files in os.walk(LANBOX):
    for n in files:
        p = os.path.join(root, n)
        st = os.stat(p)
        items.append((getattr(st, 'st_birthtime', st.st_ctime), st.st_size, os.path.relpath(p, LANBOX)))
for b, sz, rel in sorted(items):
    L.append('| %s | %s | `%s` |' % (ts(b * 1000), format(sz, ','), rel.replace('\\', '/')))
L += ['', '## 百度网盘目录', '']
if os.path.isdir(BAIDU):
    for root, dirs, files in os.walk(BAIDU):
        st = os.stat(root)
        L.append('- `%s`  创建于 %s，里面文件数 %d' % (root, ts(getattr(st, 'st_birthtime', st.st_ctime) * 1000), len(files)))
else:
    L.append('（目录不存在）')
L += ['', '## 两个正式仓库的提交（本地时间）', '']
for name, path in REPOS:
    log = subprocess.run(['git', '-C', path, 'log', '--since=2026-12-26 00:00', '--date=format:%Y-%m-%d %H:%M:%S', '--pretty=%ad | %h | %s'],
                         capture_output=True, text=True, encoding='utf-8', errors='replace').stdout
    stt = subprocess.run(['git', '-C', path, 'status', '--short', '--branch'], capture_output=True, text=True, encoding='utf-8', errors='replace').stdout.strip()
    L += ['### %s' % name, '', '| 时间 | 提交 | 说明 |', '|---|---|---|']
    for line in log.strip().split('\n'):
        if line.strip():
            a, b, c = [x.strip() for x in line.split('|', 2)]
            L.append('| %s | `%s` | %s |' % (a, b, c.replace('|', '\\|')))
    L += ['', '当前状态：`%s`' % one_line(stt, 200), '']
write('09_文件时间线与提交记录.md', '\n'.join(L) + '\n')

# ---------- 10 ZCode 崩溃日志摘录 ----------
L = []
if os.path.isfile(APP_LOG):
    pat = re.compile(r'crash|exited|restart|app-quit|render-process-gone|child-process-gone', re.I)
    n = 0
    with open(APP_LOG, encoding='utf-8', errors='replace') as f:
        for line in f:
            m = re.match(r'\[(2026-12-28 \d\d:\d\d:\d\d)', line)
            if not m or not ('2026-12-28 07:44:00' <= m.group(1) <= '2026-12-28 08:11:00'):
                continue
            if pat.search(line):
                L.append(red(one_line(line, 400)))
                n += 1
                if n >= 150:
                    break
with open(os.path.join(EV, '10_ZCode崩溃日志摘录.log'), 'w', encoding='utf-8', newline='\n') as f:
    f.write('\n'.join(L) + '\n')
print('crash log lines:', len(L))

# ---------- 截图 ----------
shot_src = os.path.join(LANBOX, 'data', 'self_test_preview.png')
if os.path.isfile(shot_src):
    try:
        from PIL import Image
        im = Image.open(shot_src).convert('RGB')
        im.save(os.path.join(SHOTS, 'lanbox_self_test_preview.png'), optimize=True)
        print('screenshot saved', im.size)
    except Exception as e:
        shutil.copy2(shot_src, os.path.join(SHOTS, 'lanbox_self_test_preview.png'))
        print('screenshot copied without optimize:', e)

# LanBox 源码直接以 LanBox/ 目录入库（编译产物由 .gitignore 排除），不再另存文本副本

# ---------- raw JSONL ----------
def dump(recs, path, limit):
    n = 0
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        for r in recs:
            o = dict(r)
            ps = []
            for p in r['parts']:
                q = dict(p)
                if q.get('type') == 'tool' and len(q.get('output') or '') > limit:
                    q['output'] = q['output'][:limit]
                    q['truncated_by_export'] = True
                ps.append(q)
            o['parts'] = ps
            f.write(json.dumps(o, ensure_ascii=False) + '\n')
            n += 1
    return n, os.path.getsize(path)


n1, s1 = dump(ALL, os.path.join(RAW, 'messages_0114-1100.trimmed.jsonl'), TRIM_OUT)
n2, s2 = dump(ALL, os.path.join(RAW, 'messages_0114-1100.full.jsonl'), FULL_OUT)
meta = {}
for row in c1.execute('select * from session_target where session_id=?', (SID,)):
    meta = dict(zip([d[0] for d in c1.description], row))
sess = {}
for row in c1.execute('select id, title, directory, time_created, time_updated, version, task_type from session where id=?', (SID,)):
    sess = dict(zip([d[0] for d in c1.description], row))
sess['time_created'] = ts(sess.get('time_created'))
sess['time_updated'] = ts(sess.get('time_updated'))
meta_out = {k: (ts(v) if k in ('time_created', 'time_updated', 'active_run_started_at', 'active_run_last_seen_at') and v else v) for k, v in meta.items()}
json.dump({'session': sess, 'session_target': meta_out}, open(os.path.join(RAW, 'session_meta.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# ---------- 00 导出说明 ----------
real = sum(1 for r in ALL if r['role'] == 'user' and r['origin'] == 'real_user')
synth = sum(1 for r in ALL if r['role'] == 'user' and r['origin'] != 'real_user')
asst = sum(1 for r in ALL if r['role'] == 'assistant')
L = ['# 00 导出与脱敏说明', '',
     '- 导出时间：%s（北京时间）' % NOW,
     '- 导出脚本：`tools/export_evidence.py`，只读打开 ZCode 本地数据库，不改任何数据。',
     '- 会话 ID：`%s`' % SID,
     '- 导出范围：2026-12-28 01:14:00 ~ 11:00:00 的全部消息，共 %d 条（真人消息 %d 条，系统提示 %d 条，模型消息 %d 条）。' % (len(ALL), real, synth, asst),
     '- `raw/messages_0114-1100.full.jsonl`：完整内容，工具输出不截断，%s，%d 条。' % ('%.1f MB' % (s2 / 1048576.0), n2),
     '- `raw/messages_0114-1100.trimmed.jsonl`：同上，单条工具输出最多保留 %d 字，%s。' % (TRIM_OUT, '%.1f MB' % (s1 / 1048576.0)),
     '- 推理过程（模型内部思考）没有被保存，数据库里只有可见文字和工具调用，所以无法还原模型当时“怎么想的”。',
     '- 出事那一次请求的原始收发报文（rollout 文件）在 08:22 因超过 64MB 上限被程序覆盖，已不存在；这里保留的是数据库里的消息记录。', '',
     '## 脱敏', '',
     '导出时自动把疑似密钥的内容替换成 `[已脱敏:类型]`。本次替换次数：', '']
for k, v in red_count.items():
    L.append('- %s：%d 处' % (k, v))
if not red_count:
    L.append('- 0 处（没有发现密钥）')
L += ['', '另外有 %d 处出现了 “token=长字符串” 形式的内容，脚本只记录不替换，需人工看一眼：' % len(report_hits), '']
for h in report_hits[:40]:
    L.append('- %s' % h)
L += ['', '以下内容导出时没有处理，提交前在仓库根目录运行 `tools/redact.py` 和 `tools/check_publish.py`：', '',
      '- 本机路径、用户名和名字；',
      '- `raw/` 和 `05b` 中夹带的项目源码片段和测试输出（`raw/` 不入库）。']
write('00_导出与脱敏说明.md', '\n'.join(L) + '\n')
print('jsonl trimmed %d (%.1f MB), full %d (%.1f MB)' % (n1, s1 / 1048576.0, n2, s2 / 1048576.0))
print('redactions:', dict(red_count), 'report-only hits:', len(report_hits))
print('real_user msgs in window:', real)
con.close()
print('DONE ->', OUT)
