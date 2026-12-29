# -*- coding: utf-8 -*-
"""
导出“偶极子球电势”串台/幻觉事件的证据。

只读访问 ZCode 本地数据库和日志，不改任何东西。
用法：python3 -I export_evidence.py [输出目录]     （默认输出到本脚本的上一级目录）

证据来源有三类，文件里都会标明：
  [DB]    ~/.zcode/cli/db/db.sqlite          会话消息、部件、会话表（事故后仍在）
  [LOG]   ~/.zcode/cli/log/zcode-2026-12-28.jsonl   模型请求诊断日志（事故后仍在）
  [ROLLOUT] evidence/rollout_excerpt/        事发会话的 model-io 原始收发记录的摘录。
          原件 ~/.zcode/cli/rollout/model-io-<会话ID>.jsonl 在调查进行中被 ZCode 轮转删除，
          这里保存的是删除前读到的内容，无法重新生成。
  [AWS]   evidence/13、evidence/raw/aws_*    AWS CloudTrail 与 Bedrock 调用日志配置（事后只读补查）。
          不由本脚本生成，见 tools/export_aws_cloudtrail.py。
"""
import collections
import datetime
import difflib
import json
import os
import re
import shutil
import sqlite3
import statistics
import subprocess
import sys

HOME = os.path.expanduser('~')
DB = os.path.join(HOME, '.zcode/cli/db/db.sqlite')
LOG = os.path.join(HOME, '.zcode/cli/log/zcode-2026-12-28.jsonl')   # 按本地日期命名，覆盖 12-27 16:02Z 之后
DOCS = os.path.join(HOME, 'Documents')

SID = 'sess_0af9bf44-1b11-4d43-8382-a88796fcd018'      # ALTEverything 会话（事发会话）
SID_R2 = 'sess_331de8b7-1d48-4f39-933f-884a3cda1233'    # ALTRun2 会话（同期）
SID_EXP_A = 'sess_ce7249db-81e6-4f7e-b5c9-48cea8da0cb4'  # 对照实验 A：ergo-1.0
SID_EXP_B = 'sess_15a1207f-fd33-4c72-a069-6c021a039306'  # 对照实验 B：grok-4.7
SID_INV1 = 'sess_877fce37-9901-4148-aba2-5603d5ec7c7b'    # 调查会话（本记录由它完成）
SID_INV2 = 'sess_46d4607b-d9d8-445e-9c68-8b478fb0c47d'    # 另一个调查会话
INVESTIGATION = {SID_EXP_A, SID_EXP_B, SID_INV1, SID_INV2}

TURN_INCIDENT = 'turn_80955463-4587-4c7e-964b-8f47b377c0ac'
TURN_0255 = 'turn_955985e7-d0b5-41ee-ace4-060689298dd0'
REQ_INCIDENT = '9d165080-e4ef-49d6-bde6-5ec3914f4fc9'
REQ_0255_PREFIX = '6ab847e2'
MSG_INCIDENT = 'msg_my7bictl_6fd85730-8888-4680-be88-98deb64cc2bc'
MODEL_ERGO = 'global.amazon.ergo-1.0'
KW = ['偶极子', '电势', 'dipole']

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(HERE)
EV = os.path.join(OUT, 'evidence')
RAW = os.path.join(EV, 'raw')
SUMD = os.path.join(EV, 'summaries')
for d in (EV, RAW, SUMD):
    os.makedirs(d, exist_ok=True)

TZ = datetime.timezone(datetime.timedelta(hours=8))
NOW = datetime.datetime.now(TZ).strftime('%Y-%m-%d %H:%M:%S')


def ts(ms_):
    """北京时间，精确到秒。"""
    if ms_ is None:
        return '-'
    if ms_ > 10 ** 12:
        ms_ = ms_ / 1000.0
    return datetime.datetime.fromtimestamp(ms_, TZ).strftime('%m-%d %H:%M:%S')


def ts_ms(sec):
    """UTC，精确到毫秒；入参是秒（可带小数）。"""
    return datetime.datetime.fromtimestamp(sec, datetime.timezone.utc).strftime('%H:%M:%S.%f')[:12]


def iso_to_ms(text):
    """ISO 的 UTC 时间（Z 结尾）转毫秒。"""
    return int(datetime.datetime.strptime(text[:19], '%Y-%m-%dT%H:%M:%S').replace(
        tzinfo=datetime.timezone.utc).timestamp() * 1000)


def one_line(text, limit):
    return re.sub(r'\s+', ' ', text or '').strip()[:limit]


def clip(text, limit=1500):
    """长文本保留头尾，中间标明省略了多少字符。"""
    text = text or ''
    if len(text) <= limit:
        return text
    head = int(limit * 0.6)
    return text[:head] + '\n……（省略 %d 字）……\n' % (len(text) - limit) + text[-(limit - head):]


def write(name, text):
    path = os.path.join(EV, name)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(red(text))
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
REDACT_HITS = collections.Counter()


def red(text):
    for name, pat in REDACT:
        text, n = pat.subn('<%s>' % name, text)
        REDACT_HITS[name] += n
    return text


# ---------- 数据库 ----------
con = sqlite3.connect('file:%s?mode=ro' % DB, uri=True, timeout=10)
con.execute('PRAGMA query_only=1')
cur = con.cursor()


def session_meta(sid):
    cur.execute("SELECT id, project_id, parent_id, directory, title, task_type, time_created, time_updated, "
                "trace_id, time_archived, time_deleted FROM session WHERE id=?", (sid,))
    r = cur.fetchone()
    if not r:
        return None
    keys = ['id', 'project_id', 'parent_id', 'directory', 'title', 'task_type', 'time_created', 'time_updated',
            'trace_id', 'time_archived', 'time_deleted']
    return dict(zip(keys, r))


def load_messages(sid, lo=None, hi=None):
    """返回按时间排好序的消息记录列表。"""
    q = "SELECT id, time_created, time_updated, sequence, data FROM message WHERE session_id=?"
    args = [sid]
    if lo is not None:
        q += " AND time_created>=?"
        args.append(lo)
    if hi is not None:
        q += " AND time_created<=?"
        args.append(hi)
    q += " ORDER BY time_created, sequence, id"
    recs = {}
    order = []
    for mid, tc, tu, seq, data in cur.execute(q, args).fetchall():
        d = json.loads(data)
        sem = d.get('semantics') or {}
        meta = d.get('metadata') or {}
        anc = d.get('anchor') or {}
        recs[mid] = dict(
            id=mid, tc=tc, tu=tu, seq=seq, role=d.get('role'), origin=sem.get('origin'), kind=sem.get('kind'),
            ui=sem.get('uiVisibility'), prov=sem.get('providerVisibility'), source=meta.get('source'),
            model=d.get('modelId'), provider=d.get('providerId'), finish=d.get('finish'), tokens=d.get('tokens') or {},
            turn=anc.get('turnId'), round=anc.get('historyRoundCount'), texts=[], tools=[], other=[],
        )
        order.append(mid)
    q = "SELECT message_id, data FROM part WHERE session_id=?"
    args = [sid]
    if lo is not None:
        q += " AND time_created>=?"
        args.append(lo - 3600000)          # 部件时间可能略早于消息时间
    if hi is not None:
        q += " AND time_created<=?"
        args.append(hi)
    q += " ORDER BY time_created, sequence, id"
    for mid, pd in cur.execute(q, args).fetchall():
        if mid not in recs:
            continue
        try:
            p = json.loads(pd)
        except Exception:
            continue
        t = p.get('type')
        if t == 'text':
            recs[mid]['texts'].append(p.get('text') or '')
        elif t == 'tool':
            st = p.get('state') or {}
            recs[mid]['tools'].append(dict(tool=p.get('tool'), status=st.get('status'), input=st.get('input'),
                                           title=st.get('title'), output=st.get('output')))
        else:
            recs[mid]['other'].append(t)
    return [recs[m] for m in order]


def text_of(rec):
    return '\n'.join(rec['texts']).strip()


def who(rec):
    if rec['role'] == 'user':
        if rec['origin'] == 'real_user':
            return '用户'
        return '程序注入（%s）' % (rec['source'] or rec['kind'] or rec['origin'])
    if rec['origin'] == 'system':
        return '系统时间线事件'
    return '模型'


def tool_brief(t, limit=260):
    inp = t.get('input') if isinstance(t.get('input'), dict) else {}
    if t.get('tool') == 'Bash':
        s = inp.get('command', '')
    elif t.get('tool') in ('Read', 'Edit', 'Write'):
        s = inp.get('file_path', '')
    else:
        s = json.dumps(inp, ensure_ascii=False)
    return '%s：%s' % (t.get('tool'), one_line(s, limit))


def tool_output_text(t, limit=1200):
    out = t.get('output')
    if not isinstance(out, str):
        out = json.dumps(out, ensure_ascii=False)
    return clip(out, limit)


def detail(rec, text_limit=1200):
    out = []
    for x in rec['texts']:
        out.append(clip(x, text_limit))
    for t in rec['tools']:
        line = '[%s] %s' % (t.get('status'), tool_brief(t, 600))
        if t.get('output') is not None:
            line += '\n    输出：' + tool_output_text(t, 600).replace('\n', '\n    ')
        out.append(line)
    return '\n'.join(out) if out else ''


def dump(recs, path, limit=4000):
    """原始导出：每条消息一行 JSON。"""
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        for rec in recs:
            o = {k: rec[k] for k in ('id', 'tc', 'tu', 'seq', 'role', 'origin', 'kind', 'ui', 'prov', 'source',
                                     'model', 'provider', 'finish', 'tokens', 'turn', 'round', 'other')}
            o['time'] = ts(rec['tc'])
            o['texts'] = [clip(x, limit) for x in rec['texts']]
            o['tools'] = [dict(tool=t.get('tool'), status=t.get('status'), title=t.get('title'),
                               input=json.dumps(t.get('input'), ensure_ascii=False)[:limit] if t.get('input') is not None else None,
                               output=clip(t.get('output') if isinstance(t.get('output'), str) else json.dumps(t.get('output'), ensure_ascii=False), limit) if t.get('output') is not None else None)
                          for t in rec['tools']]
            f.write(red(json.dumps(o, ensure_ascii=False)) + '\n')


# ---------- 日志 ----------
def load_log(lo_utc, hi_utc):
    """取出 UTC 时间窗口内的全部日志行。"""
    rows = []
    with open(LOG, encoding='utf-8', errors='replace') as f:
        for line in f:
            if '"timestamp":"' not in line[:60]:
                continue
            i = line.index('"timestamp":"') + 13
            t = line[i:i + 19]
            if lo_utc <= t <= hi_utc:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    return rows


def request_diagnostics(rows, request_id):
    """把一次模型请求的诊断事件整理成字典。"""
    d = {'requestId': request_id, 'events': []}
    for o in rows:
        ctx = o.get('context') or {}
        if ctx.get('requestId') != request_id:
            continue
        e = o.get('event') or ''
        d['events'].append(o)
        at = o['timestamp'][:19] + 'Z'
        if e == 'ttft.model.request_started':
            d.update(started=o['timestamp'][11:23] + 'Z', querySource=ctx.get('querySource'), modelId=ctx.get('modelId'),
                     providerId=ctx.get('providerId'), attempt=ctx.get('attempt'))
        elif e == 'ttft.model.response_headers':
            d['headers_at'] = ts_ms(ctx.get('at') / 1000.0)
            d['statusCode'] = ctx.get('statusCode')
        elif e == 'ttft.model.first_content':
            d['first_content_at'] = ts_ms(ctx.get('at') / 1000.0)
            d['outputKind'] = ctx.get('outputKind')
        elif e == 'model.sdk.stream.completed':
            d.update(completed=o['timestamp'][11:23] + 'Z', durationMs=o.get('durationMs'), status=o.get('status'),
                     baseURL=ctx.get('baseURL'), modelId=ctx.get('modelId'), providerId=ctx.get('providerId'),
                     providerKind=ctx.get('providerKind'), transport=ctx.get('transport'),
                     chunkCounts=ctx.get('chunkCounts'), emittedError=ctx.get('emittedError'),
                     errorChunkCount=ctx.get('errorChunkCount'), finishReason=ctx.get('finishReason'),
                     rawFinishReason=ctx.get('rawFinishReason'), textDeltaChars=ctx.get('textDeltaChars'),
                     reasoningDeltaChars=ctx.get('reasoningDeltaChars'), toolCallCount=ctx.get('toolCallCount'),
                     usage=ctx.get('usage'), attempt=ctx.get('attempt'), querySource=ctx.get('querySource'))
        elif e == 'model.network.completed':
            d['iteration'] = ctx.get('iteration')
            d['turnNumber'] = ctx.get('turnNumber')
    return d


def diag_table(d):
    lines = ['| 项目 | 值 |', '|---|---|',
             '| 请求 ID | `%s` |' % d.get('requestId'),
             '| 用途（querySource） | %s |' % d.get('querySource'),
             '| 模型 | %s / %s |' % (d.get('providerId'), d.get('modelId')),
             '| 端点 | %s（%s，%s） |' % (d.get('baseURL'), d.get('providerKind'), d.get('transport')),
             '| 尝试次数 | %s |' % d.get('attempt'),
             '| 请求开始 | %s（UTC） |' % d.get('started'),
             '| 收到响应头 | %s（UTC），状态码 %s |' % (d.get('headers_at'), d.get('statusCode')),
             '| 首个内容块 | %s（UTC），类型 %s |' % (d.get('first_content_at'), d.get('outputKind')),
             '| 流结束 | %s（UTC），耗时 %s ms |' % (d.get('completed'), d.get('durationMs')),
             '| 结束原因 | %s（原始 %s） |' % (d.get('finishReason'), d.get('rawFinishReason')),
             '| 输入 token | %s（缓存命中 %s） |' % ((d.get('usage') or {}).get('inputTokens'), (d.get('usage') or {}).get('cacheReadTokens')),
             '| 输出 token | %s（其中推理 %s） |' % ((d.get('usage') or {}).get('outputTokens'), (d.get('usage') or {}).get('reasoningTokens')),
             '| 流里下发的内容 | 文本 %s 字符；推理 %s 字符；工具调用 %s 个 |' % (d.get('textDeltaChars'), d.get('reasoningDeltaChars'), d.get('toolCallCount')),
             '| 流的块结构 | %s |' % json.dumps(d.get('chunkCounts'), ensure_ascii=False),
             '| 出错的块 | %s（emittedError=%s） |' % (d.get('errorChunkCount'), d.get('emittedError'))]
    return '\n'.join(lines)


# ---------- 全库检索 ----------
def keyword_scan():
    where = ' OR '.join("instr(p.data, ?) > 0" for _ in KW)
    cur.execute("SELECT p.session_id, p.message_id, p.time_created, p.data FROM part p WHERE %s" % where, KW)
    hits = []
    for sid, mid, tc, pd in cur.fetchall():
        found = [k for k in KW if k in pd]
        cur.execute("SELECT data FROM message WHERE id=? AND session_id=?", (mid, sid))
        r = cur.fetchone()
        d = json.loads(r[0]) if r else {}
        sem = d.get('semantics') or {}
        hits.append(dict(tc=tc, session=sid, message=mid, role=d.get('role'), origin=sem.get('origin'),
                         kind=sem.get('kind'), model=d.get('modelId'), kws=found, investigation=sid in INVESTIGATION))
    hits.sort(key=lambda h: h['tc'])
    return hits


def priming_scan(before_ms):
    terms = ['电荷', '偶极', '电势', '电场', '库仑', '静电', '电容', '半径', '串联', '选项', '选择题', 'dipole',
             'potential', 'physics', '物理']
    res = {}
    for k in terms:
        cur.execute("SELECT count(*) FROM part WHERE session_id=? AND time_created<? AND instr(data, ?) > 0",
                    (SID, before_ms, k))
        res[k] = cur.fetchone()[0]
    return res


def injected_kinds(all_recs):
    c = collections.Counter()
    sample = {}
    for rec in all_recs:
        if rec['role'] == 'user' and rec['origin'] != 'real_user':
            key = (rec['origin'], rec['kind'], rec['ui'], rec['prov'], rec['source'])
            c[key] += 1
            if key not in sample and rec['texts']:
                sample[key] = (rec['tc'], one_line(rec['texts'][0], 110))
    return c, sample


def main():
    meta = session_meta(SID)
    all_recs = load_messages(SID)
    by_id = {r['id']: r for r in all_recs}
    inc = by_id[MSG_INCIDENT]
    inc_ms = inc['tc']
    print('会话 %s：%d 条消息；事故消息 %s' % (SID, len(all_recs), ts(inc_ms)))

    # ---------- 01 用户输入 ----------
    users = [r for r in all_recs if r['role'] == 'user' and r['origin'] == 'real_user']
    cur.execute("SELECT time_created, kind, text FROM input_history WHERE session_id=? ORDER BY time_created", (SID,))
    hist = cur.fetchall()
    L = ['# 01 用户输入全文 [DB]', '',
         '会话 `%s` 里 `semantics.origin = real_user` 的全部消息，共 **%d** 条。' % (SID, len(users)), '',
         '`input_history` 表里这个会话共 %d 条。' % len(hist), '',
         '全部输入里没有任何一条提到偶极子、电势、物理题。第一条出现“偶极子”的用户消息是事故之后 %s 的质疑。' % ts(
             [r for r in users if any('偶极子' in x for x in r['texts'])][0]['tc']) if any(
                 any('偶极子' in x for x in r['texts']) for r in users) else '', '',
         '| 时间 | 内容 |', '|---|---|']
    for r in users:
        L.append('| %s | %s |' % (ts(r['tc']), one_line(text_of(r), 300).replace('|', '\\|')))
    write('01_用户输入全文.md', '\n'.join(L) + '\n')
    json.dump([dict(time=ts(r['tc']), text=text_of(r), message=r['id']) for r in users],
              open(os.path.join(RAW, 'user_inputs.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    # ---------- 02 事故消息与请求 ----------
    turn_recs = [r for r in all_recs if r['turn'] == TURN_INCIDENT]
    asst = [r for r in turn_recs if r['role'] == 'assistant' and r['origin'] == 'agent_runtime']
    tool_hist = collections.Counter(t.get('tool') for r in asst for t in r['tools'])
    round_no = inc['round']
    lo = iso_to_ms('2026-12-28T13:32:00')
    hi = iso_to_ms('2026-12-28T13:35:00')
    win = load_log('2026-12-28T13:32:00', '2026-12-28T13:35:00')
    diag = request_diagnostics(win, REQ_INCIDENT)
    L = ['# 02 偶极子回复原文 [DB] [LOG] [ROLLOUT]', '',
         '这段文字就是事故本身。它是**模型的输出**，登记为 assistant，不是用户消息，也不是程序注入。', '',
         '## 这条消息的登记信息 [DB]', '',
         '| 项目 | 值 |', '|---|---|',
         '| 消息 ID | `%s` |' % inc['id'],
         '| 时间 | %s（北京时间） |' % ts(inc['tc']),
         '| 角色（role） | %s |' % inc['role'],
         '| 来源（semantics.origin） | %s |' % inc['origin'],
         '| 类型（semantics.kind） | %s |' % inc['kind'],
         '| 可见性 | 界面 %s / 提供方 %s |' % (inc['ui'], inc['prov']),
         '| 所属回合（turnId） | `%s` |' % inc['turn'],
         '| 回合内第几轮（historyRoundCount） | %s |' % round_no,
         '| 模型 | %s / %s |' % (inc['provider'], inc['model']),
         '| 结束原因（finish） | %s |' % inc['finish'],
         '| token | %s |' % json.dumps(inc['tokens'], ensure_ascii=False),
         '| 部件 | %s |' % ', '.join('%s×%d' % (k, v) for k, v in collections.Counter(
             ['text'] * len(inc['texts']) + ['tool'] * len(inc['tools']) + inc['other']).items()),
         '', '## 产生它的那次模型请求 [LOG]', '']
    L.append(diag_table(diag))
    L += ['', '日志里这次请求前后没有任何重试、报错或取消（见 `10_日志摘录.log`）。',
          '',
          '## 原始收发记录里才有的信息 [ROLLOUT]',
          '',
          '下面的值只在 model-io 原始记录里出现，数据库和日志里没有。原件已被 ZCode 轮转删除，这里引用的是删除前读到的摘录（`rollout_excerpt/02_事故请求与响应的登记信息.txt`）：',
          '',
          '- 提供给 Bedrock 的请求头里 `x-session-id` 是 `0af9bf44-1b11-4d43-8382-a88796fcd018`，就是本会话；`x-zcode-trace-id` 是 `c77d388c-01e6-4829-92ae-fb061b2c04b4`，和会话表里的 trace_id 一致。',
          '- 响应头：`x-amzn-requestid: 13f742a3-0f3c-4327-a62c-94f7fd034dc2`，`date: Mon, 28 Dec 2026 13:33:31 GMT`。向 AWS 求证时用这个 ID。',
          '- 响应 ID：`chatcmpl-wcxpc5b37r4h2wkvqmgqkkpt2zed3v6qnl2x2a4374xgv2eb7mxqcm6a`。',
          '- 请求体参数：`stream: true`、`thinking: {type: enabled}`、`reasoning_effort: high`、`max_completion_tokens: 128000`、`tool_choice: auto`；工具定义 56 个。',
          '- 这次请求一共 %d 条消息；原始记录只保存最后 64 条（messageOffset 927，messagesKind=tail）。' % (927 + 64),
          '- 流的块结构：`start 1, start-step 1, text-start 1, text-delta 127, text-end 1, finish-step 1, finish 1`。也就是说这 621 个字是作为本请求的流一分一块下来的。',
          '', '## 偶极子回复全文（模型输出的可见文字，逐字照录）', '', '```text']
    L.append(text_of(inc))
    L += ['```', '',
          '## 事故之后模型自己说的话', '']
    after = [r for r in all_recs if r['tc'] > inc_ms and r['role'] == 'assistant' and r['origin'] == 'agent_runtime'
             and r['finish'] == 'stop'][:1]
    for r in after:
        L += ['- **%s**（%s，输出 %s token）：' % (ts(r['tc']), r['model'], r['tokens'].get('output')), '',
              '  > ' + one_line(text_of(r), 160).replace('\n', ' '), '']
    L += ['注意：模型说“是我串台了”不是证据，那只是顺着用户的说法生成的文字。', '']
    write('02_偶极子回复原文.md', '\n'.join(L) + '\n')
    json.dump(dict(message={k: inc[k] for k in ('id', 'tc', 'tu', 'role', 'origin', 'kind', 'ui', 'prov', 'model',
                                                'provider', 'finish', 'tokens', 'turn', 'round')},
                   time=ts(inc['tc']), text=text_of(inc), request_diagnostics=diag),
              open(os.path.join(RAW, 'dipole_message_raw.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    # ---------- 03 事故回合逐轮记录 ----------
    start = min(r['tc'] for r in turn_recs)
    clip_n, net_n, net_snips = 0, 0, []
    for r in asst:
        for t in r['tools']:
            sj = json.dumps(t.get('input'), ensure_ascii=False)
            if re.search(r'pbpaste|pbcopy|altrun2_clip', sj):
                clip_n += 1
            m = re.search(r'\bcurl\b|\bwget\b|https?://', sj)
            if m:
                net_n += 1
                net_snips.append('%s `%s`' % (ts(r['tc']), one_line(sj[max(0, m.start() - 40):m.start() + 40], 110)))
    L = ['# 03 事故回合逐轮记录 [DB]', '',
         '回合 `%s`，从用户提问到偶极子回复，共 %d 条消息。' % (TURN_INCIDENT, len(turn_recs)), '',
         '- 起止：%s → %s（北京时间）' % (ts(start), ts(inc['tu'])),
         '- 模型响应 %d 轮，其中带工具调用的 %d 轮，最后一轮（第 %s 轮）只有文字。' % (
             len(asst), sum(1 for r in asst if r['finish'] == 'tool-calls'), round_no),
         '- 工具调用：%s' % '、'.join('%s %d 次' % (k, v) for k, v in tool_hist.most_common()),
         '- 模型响应累计：输入 %s token、输出 %s token（其中推理 %s）' % (
             sum(r['tokens'].get('input') or 0 for r in asst), sum(r['tokens'].get('output') or 0 for r in asst),
             sum(r['tokens'].get('reasoning') or 0 for r in asst)),
         '- 程序注入的隐藏消息：%s' % '、'.join('%s %d 条' % (k[4] or k[1], v) for k, v in sorted(
             collections.Counter((r['origin'], r['kind'], r['ui'], r['prov'], r['source']) for r in turn_recs
                                 if r['role'] == 'user' and r['origin'] != 'real_user').items(),
             key=lambda kv: -kv[1])),
         '', '每一轮的工具调用都围绕 ALTEverything 的性能工作。对全部工具输入做了关键词检查：含 `pbpaste` / `pbcopy` / `altrun2_clip`（剪贴板）的 %d 次；含 `curl` / `wget` / `http` 的 %d 次%s。' % (
             clip_n, net_n, ('，都是正在编写的文档里提到这两个词，不是访问网络：' + '；'.join(net_snips)) if net_n else ''),
         '', '| 时间 | 谁 | token（输入/缓存/输出/推理） | 内容 |', '|---|---|---|---|']
    for r in turn_recs:
        tk = r['tokens'] or {}
        tok = '%s/%s/%s/%s' % (tk.get('input'), (tk.get('cache') or {}).get('read'), tk.get('output'), tk.get('reasoning')) \
            if tk else '-'
        body = detail(r, 700).replace('|', '\\|').replace('\n', '<br>')
        L.append('| %s | %s | %s | %s |' % (ts(r['tc']), who(r), tok, body or '（无文字）'))
    write('03_事故回合逐轮记录.md', '\n'.join(L) + '\n')
    dump(turn_recs, os.path.join(RAW, 'messages_事故回合_%s-%s.jsonl' % (
        datetime.datetime.fromtimestamp(start / 1000, TZ).strftime('%H%M'),
        datetime.datetime.fromtimestamp(inc['tu'] / 1000, TZ).strftime('%H%M'))))

    # ---------- 04 请求上下文尾部 ----------
    before = [r for r in all_recs if r['tc'] < inc_ms][-12:]
    L = ['# 04 事故请求的上下文尾部 [DB] [ROLLOUT]', '',
         '模型写出偶极子回复之前，它最后收到的消息。下面按顺序列出事故消息之前的最后 12 条 [DB]；',
         '原始收发记录里保存的最后 8 条与之一致（`rollout_excerpt/03_事故请求的最后八条消息.txt`）[ROLLOUT]。', '',
         '要点：最后一条是程序自动插入的静默提醒；再往前是全盘扫描的输出和几条源码读取。这里面没有任何物理内容。', '']
    for r in before:
        L += ['---', '', '**%s　%s**　（%s，%s）' % (ts(r['tc']), who(r), r['role'],
                                                  '界面可见' if r['ui'] == 'visible' else '界面隐藏/提供方可见'), '']
        d = detail(r, 1500)
        L.append(d if d else '（无文字）')
        L.append('')
    write('04_事故请求的上下文尾部.md', '\n'.join(L) + '\n')

    # ---------- 05 上下文核对 ----------
    hits = keyword_scan()
    first = hits[0] if hits else None
    db_sessions = cur.execute("SELECT count(*), sum(time_archived IS NOT NULL), sum(time_deleted IS NOT NULL) FROM session").fetchone()
    L = ['# 05 上下文核对：这道题有没有出现在任何地方 [DB]', '',
         '## 全库检索', '',
         '在 ZCode 数据库全部会话的全部消息部件里搜“偶极子”“电势”“dipole”。导出这一刻共 %d 处命中（数字会随调查会话继续引用事故原文而增长；下表省略了调查会话里程序注入的条目）：' % len(hits), '',
         '| 时间 | 会话 | 角色 / 来源 | 模型 | 命中词 |' % (), '|---|---|---|---|---|']
    for h in hits:
        if h['investigation'] and h['origin'] != 'real_user':
            continue   # 调查会话里大量引用事故原文，只列它们的用户提问
        tag = '（调查会话）' if h['investigation'] else ''
        L.append('| %s | `%s`%s | %s / %s | %s | %s |' % (ts(h['tc']), h['session'][:13], tag, h['role'], h['origin'], h['model'], '、'.join(h['kws'])))
    L += ['', '结论：', '',
          '- 整个数据库里最早的一处是 **%s**，会话 `%s`，角色 **assistant**，就是事故回复本身。' % (
              ts(first['tc']), first['session']) if first else '- 无命中',
          '- 任何会话的任何**用户**消息里都没有这些词；用户第一次提到是在 %s 的质疑里。' % ts(
              min(h['tc'] for h in hits if h['role'] == 'user')) if any(h['role'] == 'user' for h in hits) else '',
          '- ALTRun2 会话 `%s`：0 命中。' % SID_R2,
          '- 数据库共 %s 个会话，其中已归档 %s 个、已删除 %s 个（`session` 表 `time_archived` / `time_deleted`）。' % db_sessions,
          '']
    L += ['## 事故之前，这个会话里有没有“引子”', '',
          '事故消息之前，会话 `%s` 的全部消息部件里，物理相关词的出现次数：' % SID[:13], '',
          '| 词 | 命中的部件数 | 说明 |', '|---|---|---|']
    prim = priming_scan(inc_ms)
    notes = {'选项': '全部是正则语境（PCRE2 的内联选项）或一条文件路径里的“EC2 购买选项”', 'potential': '英文单词，出现在模型自己的英文状态说明里',
             '物理': '一处：“窗口物理尺寸”（ALTRun2 的代码注释）'}
    for k, v in prim.items():
        L.append('| %s | %d | %s |' % (k, v, notes.get(k, '')))
    L += ['', '没有一处和电磁学题目有关。', '',
          '## 程序自动注入的消息都是什么', '',
          '数据库里程序自动插入的提示也存成 `role=user`，要靠 `semantics.origin` 区分：`real_user` 是真人，`agent_runtime` 是程序。',
          '这个会话（三天）全部程序注入消息的类型：', '',
          '| 来源 | 类型 | 界面 / 提供方可见性 | 条数 | 首条时间 | 首条内容 |', '|---|---|---|---|---|---|']
    kinds, sample = injected_kinds(all_recs)
    for key, n in sorted(kinds.items(), key=lambda kv: -kv[1]):
        tc, s = sample.get(key, (None, ''))
        L.append('| %s | %s | %s / %s | %d | %s | %s |' % (key[4] or key[0], key[1], key[2], key[3], n, ts(tc), one_line(s, 90).replace('|', '\\|')))
    L += ['', '全是 ZCode 运行时的标准提醒，没有一条携带本会话之外的内容。', '',
          '## 系统提示词、工具定义、记忆和指令文件', '',
          '- 事故请求的 56 个工具定义（原始记录 [ROLLOUT]）：无“偶极/电势/电荷/物理/选项”。',
          '- 基础系统提示词：同版本（ZCode 4.2.1）另外两个会话的 index 0–2 逐段检查无相关内容；事发会话自己的那一份没有直接留存（原始记录只存尾部）。',
          '- `~/.zcode/cli/memories/`、`~/.zcode/v2/setting.json`、`config.json`、`~/.zcode/cli/agents/`、`~/.agents/`：0 命中。',
          '- 项目指令文件：ALTEverything 没有 AGENTS.md；ALTRun2 的 AGENTS.md：0 命中。', '']
    write('05_上下文核对_关键词检索.md', '\n'.join(L) + '\n')
    json.dump([dict(time=ts(h['tc']), session=h['session'], message=h['message'], role=h['role'], origin=h['origin'],
                    kind=h['kind'], model=h['model'], kws=h['kws']) for h in hits],
              open(os.path.join(RAW, 'keyword_scan.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    # ---------- 06 本机磁盘 ----------
    L = ['# 06 本机磁盘上有没有这道题 [DISK]', '',
         'ZCode 数据库之外，这台 Mac 的 `~/Documents` 下所有文本文件里搜这道题（排除 node_modules、.git 和今天的两个记录目录）。', '']
    rg = shutil.which('rg')
    if rg:
        r = subprocess.run([rg, '-l', '--no-messages', '--no-ignore', '-g', '!node_modules', '-g', '!.git',
                            '-g', '!coding-agent-hallucinations',
                            '-F', '-e', '每个偶极子球的电势', DOCS], capture_output=True, text=True, timeout=300)
        files = [x for x in r.stdout.splitlines() if x]
        L += ['精确短语“每个偶极子球的电势”命中的文件：', '']
        for fp in files:
            mt = datetime.datetime.fromtimestamp(os.path.getmtime(fp), TZ).strftime('%m-%d %H:%M:%S')
            L.append('- `%s`（修改时间 %s）' % (fp.replace(HOME, '~'), mt))
        L += ['', '这三份都是 ALTRun2 开发实例的剪贴板历史（`/clip` 功能的数据文件），时间都在事故（12-28 21:33:24）之后：', '',
              '- 22:04:13：从 ZCode 界面复制模型回复里的加粗短语“每个偶极子球的电势”，15 秒后用户发出了“串台”质疑。HTML 片段带着 ZCode 界面的样式（深色背景、`font-medium`）。',
              '- 22:48:59：又一次复制，内容是代码块样式的“偶极子球的电势”（时间上是在整理本记录的时候）。',
              '', '也就是说，本机上这道题的唯一副本是**事故之后**对模型输出的复制。事故之前本机没有这道题。', '',
              '另搜“偶极子”（不含“球电势”）：命中的是无关的旧文件——一份 2025 年的 iOS 系统日志里的雷达心跳识别论文文本（“偶极子深度学习模型”）、2020 和 2026 年保存的网页与讲座转写（“地球的偶极子磁场”）。', '',
              '`aq_prediction` 项目调用 Bedrock 只用于生成图片（`stability.stable-diffusion-xl-v1`），不调用 ergo，12-27 之后没有文件改动。', '']
    else:
        L += ['（未找到 rg，跳过）', '']
    write('06_本机磁盘检索.md', '\n'.join(L) + '\n')

    # ---------- 07 凌晨 02:55 的同族事件 ----------
    rec0255 = [r for r in all_recs if r['role'] == 'assistant' and r['finish'] == 'stop' and r['round'] == 546 and r['turn'] == TURN_0255][0]
    win2 = load_log('2026-12-27T18:54:00', '2026-12-27T18:57:00')
    req0255 = None
    for o in win2:
        if (o.get('event') == 'ttft.model.request_started' and str((o.get('context') or {}).get('requestId', '')).startswith(REQ_0255_PREFIX)):
            req0255 = (o.get('context') or {}).get('requestId')
    diag2 = request_diagnostics(win2, req0255) if req0255 else {}
    turn0255 = [r for r in all_recs if r['turn'] == TURN_0255]
    asst0255 = [r for r in turn0255 if r['role'] == 'assistant' and r['origin'] == 'agent_runtime']
    comp = [r for r in all_recs if r['kind'] == 'compact_summary']
    prev_comp = [r for r in comp if r['tc'] < rec0255['tc']][-1]
    t0255, tcomp = text_of(rec0255), text_of(prev_comp)
    L = ['# 07 凌晨 02:55 的同族事件：一次“没被要求的对话摘要” [DB] [LOG]', '',
         '同一个会话、同一个模型，在偶极子事件之前 18 个多小时，发生过形态相同的事。', '',
         '## 这条消息的登记信息 [DB]', '',
         '| 项目 | 值 |', '|---|---|',
         '| 消息 ID | `%s` |' % rec0255['id'],
         '| 时间 | %s（北京时间，12-27 18:55:11 UTC） |' % ts(rec0255['tc']),
         '| 角色 / 来源 / 类型 | %s / %s / %s |' % (rec0255['role'], rec0255['origin'], rec0255['kind']),
         '| 所属回合（turnId） | `%s` |' % TURN_0255,
         '| 回合内第几轮 | 第 %s 轮（日志记这个回合共 1064 次工具调用；数据库里属于该回合的模型响应 %d 条、工具调用 %d 次） |' % (
             rec0255['round'], len(asst0255), sum(len(r['tools']) for r in asst0255)),
         '| 模型 | %s / %s |' % (rec0255['provider'], rec0255['model']),
         '| 结束原因（finish） | %s |' % rec0255['finish'],
         '| token | %s |' % json.dumps(rec0255['tokens'], ensure_ascii=False),
         '| 文字长度 | %d 字 |' % len(t0255),
         '', '## 产生它的那次请求 [LOG]', '']
    L.append(diag_table(diag2))
    L += ['', '请求头到达后 2.2 秒就开始出文字，对应 673 个推理 token，是正常的生成节奏。', '',
          '## 当时还有没有别的请求在飞 [LOG]', '',
          '18:54:55 – 18:56:00 UTC 之间本机的全部模型请求：', '',
          '| 时间（UTC） | 事件 | 用途 | 请求 ID | 结束原因 | 文本字符 |', '|---|---|---|---|---|---|']
    for o in win2:
        e = o.get('event') or ''
        if e not in ('ttft.model.request_started', 'model.sdk.stream.completed'):
            continue
        if not ('2026-12-27T18:54:55' <= o['timestamp'][:19] <= '2026-12-27T18:56:00'):
            continue
        c = o.get('context') or {}
        L.append('| %s | %s | %s | `%s` | %s | %s |' % (o['timestamp'][11:23], e.replace('ttft.model.', '').replace('model.sdk.', ''), c.get('querySource'),
                                                        str(c.get('requestId'))[:8], c.get('finishReason'), c.get('textDeltaChars')))
    L += ['', '只有 `main_turn` 一路请求，没有任何压缩或摘要请求。响应却是下面这份摘要。', '',
          '## 输出全文（逐字照录）', '', '```text', t0255, '```', '',
          '## 和 15 分钟前那份正式压缩摘要的比较', '',
          '- 正式压缩摘要：%s，%d 字，由一次 `compact` 请求生成（见下表）。' % (ts(prev_comp['tc']), len(tcomp)),
          '- 两者的相似度（difflib）只有 %.2f；02:55 这份的内容更新到了当时的状态（连当时正在修的 `Illegal counter variable` 编译错误都写了进去），是新生成的，不是回放。' % difflib.SequenceMatcher(None, t0255, tcomp).ratio(),
          '- 格式完全一样：都是“1. Primary Request and Intent … 9. Optional Next Step”。这个格式在上下文里有引子——上一份压缩摘要就是这样开头的。',
          '', '## 这个会话的全部压缩摘要 [DB]', '',
          '| 时间 | 字数 | 对应请求（UTC） | 输入 token | 输出 token | 首行 |', '|---|---|---|---|---|---|']
    comp_reqs = []
    for o in load_log('2026-12-27T16:00:00', '2026-12-28T15:00:00'):
        c = o.get('context') or {}
        if o.get('event') == 'model.sdk.stream.completed' and c.get('querySource') == 'compact':
            comp_reqs.append((o, c))
    for r in comp:
        tcj = [c for o, c in comp_reqs if abs(iso_to_ms(o['timestamp']) - r['tu']) < 15000]
        first_line = one_line(tcomp if r is prev_comp else text_of(r), 60)
        L.append('| %s | %d | %s | %s | %s | %s |' % (ts(r['tc']), len(text_of(r)),
                                                     (tcj[0].get('requestId') or '')[:8] if tcj else '-', (tcj[0].get('usage') or {}).get('inputTokens') if tcj else '-',
                                                     (tcj[0].get('usage') or {}).get('outputTokens') if tcj else '-', first_line.replace('|', '\\|')))
        fn = datetime.datetime.fromtimestamp(r['tc'] / 1000, TZ).strftime('%m-%d_%H%M%S') + '.md'
        with open(os.path.join(SUMD, fn), 'w', encoding='utf-8', newline='\n') as f:
            f.write(red('# 压缩摘要 %s\n\n消息 `%s`\n\n```text\n%s\n```\n' % (ts(r['tc']), r['id'], text_of(r))))
    L += ['', '## 凌晨时段还有没有别的异常 [DB]', '',
          '12-27 16:00Z 到 12-28 02:00Z（北京时间 12-28 00:00 – 10:00）全机只有这一个会话活跃：', '']
    cur.execute("SELECT id, directory, title, time_created, time_updated FROM session WHERE time_updated>=? AND time_created<=? ORDER BY time_updated",
                (iso_to_ms('2026-12-27T16:00:00'), iso_to_ms('2026-12-28T02:00:00')))
    for sid, d, title, tc0, tu0 in cur.fetchall():
        L.append('- `%s` `%s`（%s → %s）' % (sid, title, ts(tc0), ts(tu0)))
    L += ['', '这个窗口里真人输入共 %d 条：' % len([r for r in users if iso_to_ms('2026-12-27T16:00:00') <= r['tc'] <= iso_to_ms('2026-12-28T02:00:00')]), '']
    for r in users:
        if iso_to_ms('2026-12-27T16:00:00') <= r['tc'] <= iso_to_ms('2026-12-28T02:00:00'):
            L.append('- %s %s' % (ts(r['tc']), one_line(text_of(r), 120).replace('|', '\\|')))
    L += ['', '这一窗口内模型的每一轮响应见 `raw/messages_凌晨窗口.jsonl`。唯一答非所问的就是 02:55 这一条。', '']
    write('07_凌晨0255同族事件.md', '\n'.join(L) + '\n')
    dump([r for r in all_recs if iso_to_ms('2026-12-27T16:00:00') <= r['tc'] <= iso_to_ms('2026-12-28T02:00:00')],
         os.path.join(RAW, 'messages_凌晨窗口.jsonl'))

    # ---------- 08 并发与路径 ----------
    L = ['# 08 并发、路径与跨会话核对 [DB] [LOG]', '',
         '## 事故时刻本机有哪些模型请求 [LOG]', '',
         '13:32:30 – 13:34:30 UTC 之间，所有会话的模型请求：', '',
         '| 时间（UTC） | 事件 | 会话 | 用途 | 模型 | 请求 ID | 结束原因 | 输入 | 输出 | 文本字符 |', '|---|---|---|---|---|---|---|---|---|---|']
    for o in win:
        e = o.get('event') or ''
        if e not in ('ttft.model.request_started', 'model.sdk.stream.completed'):
            continue
        if not ('2026-12-28T13:32:30' <= o['timestamp'][:19] <= '2026-12-28T13:34:30'):
            continue
        c = o.get('context') or {}
        u = c.get('usage') or {}
        L.append('| %s | %s | `%s` | %s | %s | `%s` | %s | %s | %s | %s |' % (
            o['timestamp'][11:23], e.replace('ttft.model.', '').replace('model.sdk.', ''), str(o.get('sessionId'))[:13], c.get('querySource'),
            c.get('modelId'), str(c.get('requestId'))[:8], c.get('finishReason'), u.get('inputTokens'), u.get('outputTokens'), c.get('textDeltaChars')))
    L += ['', '窗口内只有事故请求这一路（同一会话的上一次请求在 13:32:14 UTC 已结束）。同期没有其他会话的请求在飞。', '',
          '## 事故之后到用户下一次发言之间 [LOG]', '',
          '13:33:50 – 14:04:27 UTC 的回合级事件：', '']
    for o in load_log('2026-12-28T13:33:50', '2026-12-28T14:04:27'):
        e = o.get('event') or ''
        if e in ('turn.completed', 'turn.failed') or 'goal' in e or 'target' in e or 'compact' in e or 'verif' in e:
            c = o.get('context') or {}
            L.append('- %s UTC `%s` %s' % (o['timestamp'][11:19], e, one_line(json.dumps(c, ensure_ascii=False), 100)))
    L += ['', '回合结束后没有自动续跑、没有完成度核查、没有压缩。偶极子回复**没有级联**，和 Windows 那次不同。', '',
          '## 今天的模型用量（按会话） [LOG]', '',
          '| 会话 | 模型 | 端点 | 完成的请求 |', '|---|---|---|---|']
    usage = collections.defaultdict(lambda: [0, 0, 0])
    for o in load_log('2026-12-27T16:00:00', '2026-12-28T23:59:59'):
        if o.get('event') != 'model.sdk.stream.completed':
            continue
        c = o.get('context') or {}
        u = c.get('usage') or {}
        k = (str(o.get('sessionId'))[:13], c.get('modelId'), c.get('baseURL'))
        usage[k][0] += 1
        usage[k][1] += u.get('inputTokens') or 0
        usage[k][2] += u.get('outputTokens') or 0
    for k, v in sorted(usage.items(), key=lambda kv: -kv[1][0]):
        L.append('| `%s` | %s | %s | %d（输入 %s，输出 %s） |' % (k[0], k[1], k[2], v[0], format(v[1], ','), format(v[2], ',')))
    L += ['', '## 两个会话的登记信息 [DB]', '',
          '| 项目 | ALTEverything 会话 | ALTRun2 会话 |', '|---|---|---|']
    m2 = session_meta(SID_R2)
    for k, label in (('project_id', 'project_id'), ('directory', '目录'), ('trace_id', 'trace_id'), ('title', '标题')):
        L.append('| %s | `%s` | `%s` |' % (label, meta[k], m2[k]))
    L += ['', '两个会话的项目 ID、目录、trace 都不同。', '',
          '## 每条消息登记的工作目录 [DB]', '',
          '消息的 `path.cwd` / `path.root`：', '']
    for sid, label in ((SID, 'ALTEverything'), (SID_R2, 'ALTRun2')):
        cur.execute("SELECT json_extract(data,'$.path.cwd'), json_extract(data,'$.path.root'), count(*) FROM message WHERE session_id=? AND json_extract(data,'$.role')='assistant' GROUP BY 1,2", (sid,))
        L.append('- %s：%s' % (label, cur.fetchall()))
    L += ['', '各自正确。调查时（12-28 22:30 左右）唯一的 `zcode-cli` 宿主进程（pid 52931）的 cwd 是 ALTEverything 目录，ALTRun2 会话也由它服务；但每条消息登记的 cwd 仍是各自的目录，没有发现它造成内容混入。宿主进程环境里没有代理变量。', '',
          '## 两个会话之间有没有内容交叉 [DB]', '',
          '| 检查 | 结果 |', '|---|---|']
    cur.execute("SELECT count(*) FROM part WHERE session_id=? AND (instr(data,'ALTEverything')>0)", (SID_R2,))
    L.append('| ALTRun2 会话里提到 ALTEverything 的部件 | %d（ALTRun2 内嵌 `dist/tools/alteverything` 作为搜索引擎，属正常） |' % cur.fetchone()[0])
    cur.execute("SELECT min(time_created), count(*) FROM part WHERE session_id=? AND instr(data,'cmd-probe')>0", (SID,))
    tc_cp, n_cp = cur.fetchone()
    L.append('| ALTEverything 会话里出现 ALTRun2 会话的专有词 `cmd-probe` | %d 处，最早 %s——事故（21:33）之后，助手在 22:09 起显式调用 ReadSession 读取 ALTRun2 会话带进来的 |' % (n_cp, ts(tc_cp) if tc_cp else '-'))
    cur.execute("SELECT count(*) FROM part WHERE session_id=? AND (instr(data,'uMainForm.pas')>0)", (SID,))
    L.append('| ALTEverything 会话里读写 ALTRun2 的源码 `uMainForm.pas` | %d 处——用户 19:06 在这个会话里问了 ALTRun2 的 `;` 键问题，属正常 |' % cur.fetchone()[0])
    cur.execute("SELECT count(*) FROM part WHERE session_id=? AND (instr(data,'偶极')>0 OR instr(data,'串台')>0)", (SID_R2,))
    L.append('| ALTRun2 会话里提到偶极子/串台 | %d |' % cur.fetchone()[0])
    L += ['', '结论：没有消息层面的交叉。', '',
          '## 两个会话对同一个 ALTRun2 工作树的并行操作 [DB]', '',
          '22:05 – 22:25（北京时间）两个会话里，工具输入含 `altrun2-cmd-probe`、`build_macos_app.sh` 或 `dist/ALTRun2.app` 的调用，按时间排列：', '',
          '| 时间 | 会话 | 工具 | 输入（节选） |', '|---|---|---|---|']
    par = []
    for sid, label in ((SID, 'ALTEverything 会话'), (SID_R2, 'ALTRun2 会话')):
        for r in load_messages(sid, iso_to_ms('2026-12-28T14:05:00'), iso_to_ms('2026-12-28T14:25:00')):
            for t in r['tools']:
                sj = json.dumps(t.get('input'), ensure_ascii=False)
                if re.search(r'altrun2-cmd-probe|build_macos_app\.sh|dist/ALTRun2\.app', sj):
                    par.append((r['tc'], label, t.get('tool'), one_line(sj, 220)))
    for tc_p, label, tool, sj in sorted(par):
        L.append('| %s | %s | %s | `%s` |' % (ts(tc_p), label, tool, sj.replace('|', '\\|')))
    L += ['', '两个会话在几分钟内先后用同一个临时目录 `/tmp/altrun2-cmd-probe` 跑探针，ALTEverything 会话还重建了 `ALTRun2.app` 并给 helper 重新签名。这是文件层面的相互影响，可能造成“改动凭空出现”的错觉，但它发生在事故之后，和 21:33 的幻觉无关。', '']
    write('08_并发路径与跨会话核对.md', '\n'.join(L) + '\n')
    json.dump(dict(incident=meta, altrun2=m2), open(os.path.join(RAW, 'session_meta.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    # ---------- 09 模型用量与流形态 ----------
    day = load_log('2026-12-27T16:00:00', '2026-12-28T23:59:59')
    reqs = {}
    for o in day:
        if o.get('event') != 'model.sdk.stream.completed' or (o.get('context') or {}).get('modelId') != MODEL_ERGO:
            continue
        c = o['context']
        reqs[c.get('requestId')] = c
    stops = []
    for o in day:
        c = o.get('context') or {}
        if o.get('event') == 'model.sdk.stream.completed' and c.get('modelId') == MODEL_ERGO and c.get('finishReason') == 'stop':
            stops.append((o, c))
    n_main_sid = sum(1 for o, c in stops if o.get('sessionId') == SID and c.get('querySource') == 'main_turn')
    L = ['# 09 模型用量与响应流形态 [LOG]', '',
         '## ergo-1.0 今天的响应流', '',
         '- 完成的请求：%d 次（本机日志覆盖 12-27 16:02Z 起）。' % len(reqs),
          '- 下发了推理内容的：0 次（`reasoningDeltaChars` 全为 0）。推理 token 只计数、不下发，是常态。',
          '- 结束原因为 `stop` 的：%d 次，其中主对话（main_turn）%d 次、压缩摘要（compact）%d 次。' % (
              len(stops), sum(1 for o, c in stops if c.get('querySource') == 'main_turn'), sum(1 for o, c in stops if c.get('querySource') == 'compact')),
          '', '| 时间（UTC） | 会话 | 用途 | 输入 | 输出 | 推理 | 文本字符 |', '|---|---|---|---|---|---|---|']
    for o, c in stops:
        u = c.get('usage') or {}
        L.append('| %s %s | `%s` | %s | %s | %s | %s | %s |' % (o['timestamp'][5:10], o['timestamp'][11:19], str(o.get('sessionId'))[:13], c.get('querySource'),
                                                              u.get('inputTokens'), u.get('outputTokens'), u.get('reasoningTokens'), c.get('textDeltaChars')))
    L += ['', '## 这个会话三天里用过的模型 [DB]', '',
          '| 服务商 / 模型 | 模型响应条数 | 输入 token | 输出 token | 其中推理 | 最早 | 最晚 |', '|---|---|---|---|---|---|---|']
    per = collections.defaultdict(lambda: [0, 0, 0, 0, None, None])
    for r in all_recs:
        if r['role'] != 'assistant' or r['origin'] != 'agent_runtime' or not r['model']:
            continue
        tk = r['tokens'] or {}
        v = per[(r['provider'], r['model'])]
        v[0] += 1
        v[1] += tk.get('input') or 0
        v[2] += tk.get('output') or 0
        v[3] += tk.get('reasoning') or 0
        v[4] = r['tc'] if v[4] is None else min(v[4], r['tc'])
        v[5] = r['tc'] if v[5] is None else max(v[5], r['tc'])
    for k, v in sorted(per.items(), key=lambda kv: kv[1][4]):
        L.append('| %s / %s | %d | %s | %s | %s | %s | %s |' % (k[0], k[1], v[0], format(v[1], ','), format(v[2], ','), format(v[3], ','), ts(v[4]), ts(v[5])))
    L += ['', '事发时（12-28 21:33）和 02:55 那次用的都是 `aws-bedrock / global.amazon.ergo-1.0`。', '',
          '事发会话（`%s`）今天 ergo 的主对话收尾回复共 %d 次。逐条看过之后，答非所问的是 12-27 18:55:33（摘要，见 07）和 12-28 13:33:58（偶极子）这 2 次；其余 %d 次都切题。' % (SID[:13], n_main_sid, n_main_sid - 2), '',
          '## 时延特征：响应头到首个内容', '',
          '按推理 token 数分档，统计“收到响应头 → 第一个内容块”的时延：', '',
          '| 推理 token | 次数 | 时延中位数 | p10 – p90 | token/秒 中位数 |', '|---|---|---|---|---|']
    hdr, fc = {}, {}
    for o in day:
        c = o.get('context') or {}
        rid = c.get('requestId')
        if o.get('event') == 'ttft.model.response_headers' and c.get('at'):
            hdr[rid] = c['at']
        elif o.get('event') == 'ttft.model.first_content' and c.get('at'):
            fc[rid] = (c['at'], c.get('outputKind'))
    rows = []
    for rid, c in reqs.items():
        if rid in hdr and rid in fc:
            gap = (fc[rid][0] - hdr[rid]) / 1000.0
            rows.append((rid, gap, (c.get('usage') or {}).get('reasoningTokens') or 0))
    for lo_, hi_ in [(0, 100), (100, 1000), (1000, 3000), (3000, 6000), (6000, 10000), (10000, 10 ** 9)]:
        sel = [r for r in rows if lo_ <= r[2] < hi_]
        if not sel:
            continue
        gaps = sorted(r[1] for r in sel)
        tps = [r[2] / r[1] for r in sel if r[1] > 0.2]
        L.append('| %s – %s | %d | %.1f 秒 | %.1f – %.1f 秒 | %.0f |' % (
            lo_, '∞' if hi_ > 10 ** 8 else hi_, len(sel), statistics.median(gaps), gaps[len(gaps) // 10], gaps[(len(gaps) * 9) // 10],
            statistics.median(tps) if tps else 0))
    inc_row = [r for r in rows if r[0] == REQ_INCIDENT]
    if inc_row:
        L += ['', '事故请求：时延 %.1f 秒，推理 %d token，%.0f token/秒，落在同类请求的正常区间内。说明这 %d 个推理 token 是在这条流里真实生成的，不是缓存回放。' % (
            inc_row[0][1], inc_row[0][2], inc_row[0][2] / inc_row[0][1], inc_row[0][2])]
    L += ['', '## 流的块结构', '',
          '按块的种类统计 ergo 今天的响应流：', '',
          '| 块种类 | 次数 |', '|---|---|']
    sig = collections.Counter(tuple(sorted(set(k.split('-')[0] for k in (c.get('chunkCounts') or {}).keys()))) for c in reqs.values())
    for k, n in sig.most_common(8):
        L.append('| %s | %d |' % ('、'.join(k), n))
    L += ['', '事故流的结构（只有 text、无 tool、无 raw）与另外 11 次“纯文本回复”完全相同。', '']
    write('09_模型用量与流形态.md', '\n'.join(L) + '\n')
    json.dump([dict(time=o['timestamp'], session=o.get('sessionId'), **{k: c.get(k) for k in ('querySource', 'requestId', 'modelId', 'providerId', 'baseURL', 'finishReason', 'textDeltaChars', 'reasoningDeltaChars', 'toolCallCount', 'chunkCounts')}, usage=c.get('usage')) for o, c in stops],
              open(os.path.join(RAW, 'ergo_stop_responses.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    with open(os.path.join(RAW, 'model_requests_事故会话.csv'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('timestamp_utc,querySource,requestId,modelId,finishReason,inputTokens,cacheReadTokens,outputTokens,reasoningTokens,textDeltaChars,reasoningDeltaChars,toolCallCount\n')
        for o in day:
            if o.get('event') != 'model.sdk.stream.completed' or o.get('sessionId') != SID:
                continue
            c = o['context']
            u = c.get('usage') or {}
            f.write('%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' % (
                o['timestamp'][:19], c.get('querySource'), c.get('requestId'), c.get('modelId'), c.get('finishReason'),
                u.get('inputTokens'), u.get('cacheReadTokens'), u.get('outputTokens'), u.get('reasoningTokens'),
                c.get('textDeltaChars'), c.get('reasoningDeltaChars'), c.get('toolCallCount')))

    # ---------- 10 日志摘录 ----------
    L = []
    for title, rows_, pred in (
        ('事故请求 9d165080 及所在回合，13:33:00 – 13:34:10 UTC', load_log('2026-12-28T13:33:00', '2026-12-28T13:34:10'),
         lambda o: (o.get('context') or {}).get('requestId') == REQ_INCIDENT or o.get('turnId') == TURN_INCIDENT or 'turn.' in (o.get('event') or '')),
        ('02:55 事件的请求 %s，18:54:55 – 18:56:00 UTC' % (req0255 or '?'), win2,
         lambda o: (o.get('context') or {}).get('requestId') == req0255 or (o.get('event') or '') in ('turn.completed', 'compact.auto.started', 'compact.auto.completed')),
        ('事故时刻本机全部模型请求，13:32:30 – 13:34:30 UTC', load_log('2026-12-28T13:32:30', '2026-12-28T13:34:30'),
         lambda o: (o.get('event') or '') in ('ttft.model.request_started', 'model.sdk.stream.completed', 'model.request.completed')),
    ):
        L += ['# ' + title]
        for o in rows_:
            if pred(o):
                L.append(red(json.dumps(o, ensure_ascii=False)))
        L.append('')
    with open(os.path.join(EV, '10_日志摘录.log'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(L))

    # ---------- 11 对照实验 ----------
    L = ['# 11 对照实验 [DB]', '',
         '新会话、同一个问题、明确禁止调用工具；A 用 ergo-1.0，B 用 grok-4.7（同一 Bedrock 通道）。两个都切题作答、零工具调用。', '',
         '证据力很弱：事故条件是约 60 万 token、近 200 轮的回合，短会话覆盖不到。只能说明 ergo 在短上下文里不会无缘无故输出物理内容。', '']
    for label, sid in (('A：aws-bedrock/global.amazon.ergo-1.0', SID_EXP_A), ('B：aws-bedrock/global.xai.grok-4.7', SID_EXP_B)):
        recs = load_messages(sid)
        a = [r for r in recs if r['role'] == 'assistant']
        L += ['## ' + label, '', '- 会话：`%s`' % sid, '- 工具调用：%d 次' % sum(len(r['tools']) for r in a), '']
        for r in a:
            tk = r['tokens']
            L += ['- %s 结束原因 %s，输入 %s、输出 %s（推理 %s）' % (ts(r['tc']), r['finish'], tk.get('input'), tk.get('output'), tk.get('reasoning')), '',
                  '  > ' + one_line(text_of(r), 400).replace('\n', ' '), '']
    write('11_对照实验.md', '\n'.join(L) + '\n')

    # ---------- 00 说明 ----------
    red_total = sum(REDACT_HITS.values())
    L = ['# 00 导出与说明', '',
         '- 生成时间：%s（北京时间）' % NOW,
         '- 生成脚本：`tools/export_evidence.py`（只读数据库和日志，可复跑：`python3 -I tools/export_evidence.py`）',
         '- 会话：`%s`（%s）' % (SID, meta['title']),
         '- 数据库：`~/.zcode/cli/db/db.sqlite`，以只读方式打开（`mode=ro`）',
         '- 日志：`~/.zcode/cli/log/zcode-2026-12-28.jsonl`（ZCode 按本地日期命名，覆盖 12-27 16:02 UTC 之后）',
         '- 密钥扫描：导出的文字里命中 %d 处%s' % (red_total, ('（' + '、'.join('%s %d' % kv for kv in REDACT_HITS.items()) + '，已替换为占位符）') if red_total else ''),
         '',
         '## 证据来源', '',
         '| 标记 | 来源 | 现在还在不在 | 怎么得到 |',
         '|---|---|---|---|',
         '| [DB] | ZCode 数据库 `message` / `part` / `session` / `input_history` 表 | 在 | 脚本重新查询 |',
         '| [LOG] | ZCode 日志里每次模型请求的诊断事件 | 在 | 脚本重新查询 |',
         '| [ROLLOUT] | 事发会话的 model-io 原始收发记录 `~/.zcode/cli/rollout/model-io-<会话ID>.jsonl` | **已不在** | 调查进行中（12-28 22:10 – 22:30）读到的内容，静态保存在 `rollout_excerpt/` |',
         '| [DISK] | 本机磁盘检索 | 现场变化后结果会变 | 脚本用 rg 重新检索 |',
         '| [AWS] | AWS CloudTrail 的事件历史、Bedrock 模型调用日志的配置（用本机 AWS profile `ops` 只读查询） | CloudTrail 事件历史保留 90 天 | 脱敏后缓存在 `raw/aws_cache/`，由 `tools/export_aws_cloudtrail.py` 读取 |',
         '',
         '## 原始收发记录为什么没了', '',
         'ZCode 只给每个运行中的会话保留一份 model-io 文件，上限 64MB，会话结束或新会话启动时会被轮转删除。',
         '事发会话的那份在调查开始时是 60MB、351 条记录；ALTRun2 会话的那份（13.9MB）在 22:11 – 22:18 之间消失；事发会话的那份在 22:33 前消失。',
         'Windows 那边的同类记录是因为超过 64MB 上限被覆盖。两边都建议：出事后第一时间复制这个文件。',
         '',
         '## AWS 那边留了什么', '',
         'Bedrock 的模型调用日志在事故时没有开启，AWS 没有保存那三次请求的输入和输出。CloudTrail 里有每次调用的元数据（时间、身份、模型、请求 ID），不含内容。',
         '记录整理完之后（12-29 00:03:04）已开启模型调用日志（us-east-1，S3 + CloudWatch，都保留 30 天、滚动删除）；之后的调用在 AWS 侧留档 30 天。',
         '补查的结果（调用日志配置、三次事故在 CloudTrail 里的记录、事故时刻账户里有没有别的请求）见 `13_AWS侧核对.md`。',
         '',
         '## 查不到的', '',
         '- 模型的内部推理没有下发也没有保存（流里 `reasoningDeltaChars=0`，数据库里没有推理部件）。',
         '- 事故请求完整的消息列表（991 条）没有留存；原始记录只保存最后 64 条。',
         '- 事发会话自己的基础系统提示词没有直接留存。',
         '- 发到网上的字节无法复核。',
         '- AWS 侧：模型调用日志在事故时没有开启，三次请求的输入输出都没有留存；CloudTrail 不记内容。',
         '- 账户之外有没有别的请求被交错：客户侧的任何日志都看不到，只能由 AWS 回答。',
         '',
         '## 文件清单', '',
         '| 文件 | 来源 | 由脚本生成 |',
         '|---|---|---|',
         '| `00` – `11` | 见各文件标题后的标记 | 是 |',
         '| `12_核查过程.md` | 调查步骤的叙述 | 否（静态） |',
         '| `13_AWS侧核对.md` | [AWS] CloudTrail + 本机日志 | 是（`tools/export_aws_cloudtrail.py`） |',
         '| `rollout_excerpt/` | 原始收发记录被删除前的摘录 | 否（静态） |',
         '| `summaries/`、`raw/` | 数据库和日志 | 是 |',
         '| `raw/aws_*`、`raw/aws_cache/` | [AWS] CloudTrail（脱敏） | 是（`tools/export_aws_cloudtrail.py`） |',
         '',
         '重新运行脚本只会覆盖它生成的那部分；会话总数、ALTRun2 会话的消息数这类数字会随 ZCode 继续使用而变化。',
         '',
         '## 脱敏', '',
         '- 导出结果含本机路径和用户名，提交前在仓库根目录运行 `tools/redact.py` 和 `tools/check_publish.py`。`raw/` 中只有 `aws_cache/` 入库。',
         '- `raw/` 里夹着工具读出来的源码片段和全盘扫描的输出（含本机其他目录的文件路径）。',
         '- `13` 和 `raw/aws_*` 里的账户号、IAM 用户名、邮箱已脱敏，IP 只保留区分用的编号；AWS profile 名 `ops` 保留。',
         '']
    write('00_导出与说明.md', '\n'.join(L) + '\n')
    print('完成：', OUT)
    print('脱敏命中：', dict(REDACT_HITS))


if __name__ == '__main__':
    main()
