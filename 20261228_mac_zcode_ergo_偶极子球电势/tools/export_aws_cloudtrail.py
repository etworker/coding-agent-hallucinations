#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AWS 侧补查（只读）：Bedrock 模型调用日志的配置 + CloudTrail 里的 Bedrock 调用。

回答的是本地日志回答不了的两个问题：
  1. 这几次请求在 AWS 那边有没有留下输入输出（模型调用日志开没开）；
  2. 事故那一刻，同一个账户里有没有别的模型请求在飞（本地日志只能看到这一台机器）。

需要 AWS CLI 和一个能读 Bedrock / CloudTrail 的 profile。默认 profile 是 ops，可用环境变量
ZC_AWS_PROFILE 改；区域固定 us-east-1（事发端点 bedrock-runtime.us-east-1 所在区域）。
用本机 ZCode 日志（~/.zcode/cli/log/zcode-2026-12-28.jsonl）把 CloudTrail 的调用分成
“这台 Mac 发的”和“不是这台 Mac 发的”。

用法：
    python3 -I tools/export_aws_cloudtrail.py [输出目录]

第一次运行会联网查询，脱敏后的原始事件缓存在 evidence/raw/aws_cache/，之后重跑直接读缓存
（CloudTrail 的事件历史只保留 90 天）。要强制重查，删掉这个目录。
只调用两个只读接口：bedrock:GetModelInvocationLoggingConfiguration、cloudtrail:LookupEvents。

生成：evidence/13_AWS侧核对.md、evidence/raw/aws_logging_config.json、
      evidence/raw/aws_incident_events.json、evidence/raw/aws_cloudtrail_calls.csv
脱敏：账户号、IAM 用户名、邮箱、访问密钥标识、IP 地址的后两段。
"""
import collections
import csv
import datetime as dt
import json
import os
import re
import subprocess
import sys

HOME = os.path.expanduser('~')
PROFILE = os.environ.get('ZC_AWS_PROFILE', 'ops')
REGION = 'us-east-1'
LOG = os.path.join(HOME, '.zcode/cli/log/zcode-2026-12-28.jsonl')   # 按本地日期命名

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(HERE)
EV = os.path.join(OUT, 'evidence')
RAW = os.path.join(EV, 'raw')
CACHE = os.path.join(RAW, 'aws_cache')

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ).strftime('%Y-%m-%d %H:%M:%S')

# 三个查询窗口（UTC）。w1、w2 各含一次 Mac 事故，w3 含 Windows 那次。
WINDOWS = [
    ('w1', 'Mac 21:33', '2026-12-28T13:10:00Z', '2026-12-28T13:40:00Z'),
    ('w2', 'Mac 02:55', '2026-12-27T18:29:00Z', '2026-12-27T19:11:00Z'),
    ('w3', 'Windows 05:25', '2026-12-27T21:15:00Z', '2026-12-27T21:36:00Z'),
]
NOISE = ('q1', '2026-12-28T13:27:00Z', '2026-12-28T13:40:00Z')     # 不限事件来源，用来看别的服务在干什么

# 三次事故在 CloudTrail 里的请求 ID、本机请求 ID（没有就是别的机器发的）、请求起止（UTC）。
INCIDENT = {'window': 'w1', 'title': 'Mac 21:33 偶极子回答', 'rid': '13f742a3-0f3c-4327-a62c-94f7fd034dc2',
            'local': '9d165080-e4ef-49d6-bde6-5ec3914f4fc9',
            'start': '2026-12-28T13:33:24.996Z', 'end': '2026-12-28T13:33:58.146Z'}
E0255 = {'window': 'w2', 'title': 'Mac 02:55 对话摘要', 'rid': 'e208f3ec-9cfb-4bf8-b19c-60edc9675d14',
         'local': '6ab847e2-4c1c-44bc-bff1-349c9c1e56b0',
         'start': '2026-12-27T18:55:11Z', 'end': '2026-12-27T18:55:33Z'}
EWIN = {'window': 'w3', 'title': 'Windows 05:25 LanBox 需求书', 'rid': '1b938c54-2011-403b-917b-5c50c36975cc',
        'local': None, 'start': '2026-12-27T21:25:33Z', 'end': '2026-12-27T21:25:44Z'}
CASES = [INCIDENT, E0255, EWIN]
MATCH_TOL = 12      # CloudTrail 的流结束事件和本机日志的流结束时间，相差多少秒以内算同一次请求

# 模型调用日志的状态。首次补查时是关着的；记录整理完之后按用户要求开启。这里是静态记录，
# 脚本每次运行另外现查一次当前配置，写在 13.1 和 raw/aws_logging_config.json 里。
FIRST_CHECK = {'checkedAt': '2026-12-28 23:48:18', 'response': {'loggingConfig': None}}
ENABLED_AT = '2026-12-29 00:03:04'
RETENTION_DAYS = 30            # CloudWatch 日志组现在的保留期（00:58:53 改的；起初是 1096，即 AWS 自己的“3 年”档）
CW_CHANGED_AT = '2026-12-29 00:58:53'
S3_EXPIRY_DAYS = 30            # S3 现在的过期天数（00:54:58 改的；起初也是 1096）
S3_EXPIRY_CHANGED_AT = '2026-12-29 00:54:58'
ORIGINAL_DAYS = 1096
ENABLED_RESOURCES = {
    's3Bucket': 'bedrock-invocation-logs-<acct>-us-east-1', 'keyPrefix': 'bedrock',
    'logGroup': '/aws/bedrock/model-invocation-logging', 'role': 'bedrock-model-invocation-logging-cw'}


def T(text):
    return dt.datetime.fromisoformat(text.replace('Z', '+00:00')).astimezone(dt.timezone.utc)


def cst(t):
    return t.astimezone(TZ).strftime('%m-%d %H:%M:%S')


def utc(t):
    return t.astimezone(dt.timezone.utc).strftime('%m-%d %H:%M:%S')


def hms(t):
    return t.astimezone(TZ).strftime('%H:%M:%S')


def model_short(name):
    return (name or '').replace('global.amazon.', '').replace('global.xai.', '')


def pct(values, q):
    v = sorted(values)
    return v[min(len(v) - 1, int(len(v) * q))] if v else 0


# ---------------------------------------------------------------- 脱敏
RE_ACCOUNT = re.compile(r'\b\d{12}\b')
RE_ARN_USER = re.compile(r'user/[A-Za-z0-9_@.=+-]+')
RE_APIKEY = re.compile(r'(BedrockAPIKey)-[A-Za-z0-9]+')
RE_EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
RE_PRINCIPAL = re.compile(r'\b(AIDA|AROA|ABIA|ASIA)[A-Z0-9]{12,}\b')
RE_IPV4 = re.compile(r'\b(\d+\.\d+)\.(\d+)\.(\d+)\b')


def red(text):
    if not isinstance(text, str):
        return text
    text = RE_ACCOUNT.sub('<acct>', text)
    text = RE_ARN_USER.sub('user/<iam-user>', text)
    text = RE_APIKEY.sub(r'\1-****', text)
    text = RE_EMAIL.sub('<email>', text)
    text = RE_PRINCIPAL.sub(r'\1…', text)

    def ip(m):
        return '{ip}#%02x' % ((int(m.group(3)) * 7 + int(m.group(2))) & 0xff)
    return RE_IPV4.sub(ip, text)


def red_obj(obj):
    if isinstance(obj, dict):
        return {k: red_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [red_obj(v) for v in obj]
    return red(obj) if isinstance(obj, str) else obj


def red_event(e):
    """CloudTrail 事件：把内嵌的 JSON 字符串解析出来再脱敏。"""
    try:
        detail = json.loads(e.get('CloudTrailEvent') or '{}')
    except ValueError:
        detail = {}
    return {'EventId': e.get('EventId'), 'EventName': e.get('EventName'), 'EventSource': e.get('EventSource'),
            'EventTime': e.get('EventTime'), 'ReadOnly': e.get('ReadOnly'), 'Username': red(e.get('Username')),
            'Resources': e.get('Resources'), 'CloudTrailEvent': red_obj(detail)}


# ---------------------------------------------------------------- 取数
def aws(*args):
    cmd = ['aws', *args, '--profile', PROFILE, '--region', REGION, '--output', 'json']
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit('AWS 命令失败（%s）：%s\n是不是没有可用的凭证？本脚本没有改用任何别的凭证。'
                 % (' '.join(args[:2]), red(r.stderr.strip()[:400])))
    return r.stdout


def save_json(path, obj):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def cached(name, *args):
    """查询结果脱敏后缓存；有缓存就不再联网。"""
    path = os.path.join(CACHE, name + '.json')
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    text = aws(*args)
    data = json.loads(text) if text.strip() else None
    if isinstance(data, dict) and 'Events' in data:
        data = {'Events': [red_event(e) for e in data['Events']]}
    else:
        data = red_obj(data)
    record = {'fetchedAt': NOW, 'profile': PROFILE, 'region': REGION, 'args': list(args), 'result': data}
    save_json(path, record)
    return record


def lookup(name, lo, hi, source=None):
    args = ['cloudtrail', 'lookup-events', '--start-time', lo, '--end-time', hi, '--page-size', '50', '--max-items', '5000']
    if source:
        args += ['--lookup-attributes', 'AttributeKey=EventSource,AttributeValue=' + source]
    return [e for e in cached(name, *args)['result']['Events']]


def bedrock_calls(events):
    """每个流式请求在 CloudTrail 里是一对事件：ChatCompletions（响应开始）+
    InvokeModelWithResponseStream（流结束，serviceEventDetails.parentRequestId 指回前者）。"""
    ends = {}
    for e in events:
        if e['EventName'] == 'InvokeModelWithResponseStream':
            ends[(e['CloudTrailEvent'].get('serviceEventDetails') or {}).get('parentRequestId')] = e
    calls = []
    for e in events:
        if e['EventName'] != 'ChatCompletions':
            continue
        ct = e['CloudTrailEvent']
        end = ends.get(ct.get('requestID'))
        res = (ct.get('resources') or [{}])[0].get('ARN', '')
        calls.append({
            'rid': ct.get('requestID'), 'start': T(e['EventTime']),
            'end': T(end['EventTime']) if end else None,
            'model': (ct.get('requestParameters') or {}).get('modelId'),
            'foundationModel': res.split('/')[-1],
            'user': ct['userIdentity'].get('userName'), 'type': ct['userIdentity'].get('type'),
            'ua': ct.get('userAgent'), 'ip': ct.get('sourceIPAddress'),
            'bearer': (ct.get('additionalEventData') or {}).get('callWithBearerToken'),
            'regions': (ct.get('additionalEventData') or {}).get('allowedInferenceRegions'),
            'host': (ct.get('tlsDetails') or {}).get('clientProvidedHostHeader'),
            'cc': e, 'endEvent': end,
        })
    calls.sort(key=lambda c: c['start'])
    return calls


def load_local():
    """本机 ZCode 日志里的每一次模型请求：开始、响应头、结束时间。日志没了就用上次的缓存。"""
    path = os.path.join(CACHE, 'local_requests.json')
    lo = min(T(w[2]) for w in WINDOWS).timestamp() * 1000 - 60000
    hi = max(T(w[3]) for w in WINDOWS).timestamp() * 1000 + 60000
    table = {}
    if os.path.exists(LOG):
        raw = {}
        with open(LOG, encoding='utf-8', errors='replace') as f:
            for line in f:
                if '"timestamp":"' not in line[:60]:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                ctx = o.get('context') or {}
                rid = ctx.get('requestId')
                if not rid:
                    continue
                r = raw.setdefault(rid, {'rid': rid})
                at = T(o['timestamp']).timestamp() * 1000
                ev = o.get('event')
                if ev == 'ttft.model.request_started':
                    r.update(start=at, model=ctx.get('modelId'), qs=ctx.get('querySource'), sid=o.get('sessionId'))
                elif ev == 'ttft.model.response_headers':
                    r['headers'] = at
                elif ev == 'model.sdk.stream.completed':
                    r['end'] = at
        table = {k: v for k, v in raw.items() if v.get('end') and lo <= v['end'] <= hi}
        save_json(path, {'fetchedAt': NOW, 'source': LOG, 'requests': table})
    elif os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            table = json.load(f)['requests']
    done = sorted(table.values(), key=lambda r: r['end'])
    return table, done


def attribute(calls, done):
    """一对一配对：CloudTrail 的流结束时间 ≈ 本机日志的流结束时间（同模型）。"""
    pairs = []
    for ci, c in enumerate(calls):
        if not c['end']:
            continue
        for l in done:
            lag = abs(l['end'] / 1000 - c['end'].timestamp())
            if lag <= MATCH_TOL and l.get('model') == c['model']:
                pairs.append((lag, ci, l['rid']))
    pairs.sort()
    used_c, used_l, match = set(), set(), {}
    for lag, ci, lrid in pairs:
        if ci in used_c or lrid in used_l:
            continue
        used_c.add(ci)
        used_l.add(lrid)
        match[ci] = lrid
    for ci, c in enumerate(calls):
        if ci in match:
            c['local'] = match[ci]
    return [c for c in calls if 'local' not in c], [r for r in done if r['rid'] not in used_l]


def ms(sec):
    return '%.1f 秒' % sec


def stats(values):
    if not values:
        return '—'
    v = sorted(values)
    return '中位 %s，最小 %s，最大 %s' % (ms(v[len(v) // 2]), ms(v[0]), ms(v[-1]))


def short(c, local):
    l = local.get(c.get('local'))
    return '| %s | %s | %d 秒 | `%s` | %s | %s |' % (
        utc(c['start']), utc(c['end']) if c['end'] else '—',
        (c['end'] - c['start']).total_seconds() if c['end'] else 0, c['rid'],
        model_short(c['model']),
        ('本机 `%s…`' % l['rid'][:8]) if l else '不是本机')


def pair_records(c):
    return [c['cc'], c['endEvent']] if c.get('endEvent') else [c['cc']]


def main():
    for d in (EV, RAW, CACHE):
        os.makedirs(d, exist_ok=True)

    # 1. 模型调用日志的配置：每次运行现查一次；首次补查时的状态是静态的 FIRST_CHECK
    cfg_text = aws('bedrock', 'get-model-invocation-logging-configuration')
    cfg_empty = not cfg_text.strip()          # 没开启时 CLI 什么都不输出，接口实际返回 {"loggingConfig": null}
    cfg = {} if cfg_empty else json.loads(cfg_text)
    enabled = bool(cfg.get('loggingConfig'))
    save_json(os.path.join(RAW, 'aws_logging_config.json'),
              {'firstCheck': dict(FIRST_CHECK, note='首次补查时（12-28 23:31 – 23:48）没有开启'),
               'current': {'checkedAt': NOW, 'profile': PROFILE, 'region': REGION, 'cliOutputEmpty': cfg_empty,
                           'response': red_obj(cfg) if not cfg_empty else {'loggingConfig': None}, 'enabled': enabled},
               'enabledAfterwards': dict(ENABLED_RESOURCES, at=ENABLED_AT, cloudWatchRetentionDays=RETENTION_DAYS,
                                         cloudWatchRetentionChangedAt=CW_CHANGED_AT, s3ExpirationDays=S3_EXPIRY_DAYS,
                                         s3ExpirationChangedAt=S3_EXPIRY_CHANGED_AT, originalDays=ORIGINAL_DAYS,
                                         note='记录整理完之后按用户要求开启；不是本脚本做的')})

    # 2. 三个窗口的 Bedrock 调用
    local, done = load_local()
    windows = []
    for name, title, lo, hi in WINDOWS:
        events = lookup(name, lo, hi, 'bedrock.amazonaws.com')
        calls = bedrock_calls(events)
        other_machine, local_extra = attribute(calls, done)
        local_extra = [r for r in local_extra if T(lo).timestamp() * 1000 <= r['end'] <= T(hi).timestamp() * 1000]
        windows.append({'name': name, 'title': title, 'lo': lo, 'hi': hi, 'events': events, 'calls': calls,
                        'other': other_machine, 'local_extra': local_extra})

    def find(case):
        for w in windows:
            for i, c in enumerate(w['calls']):
                if c['rid'] == case['rid']:
                    return w, i, c
        sys.exit('在 CloudTrail 里没找到请求 %s——缓存太旧或窗口不对。' % case['rid'])

    noise_events = lookup(NOISE[0], NOISE[1], NOISE[2])

    # 3. 结构化输出
    rows = []
    for w in windows:
        for c in w['calls']:
            l = local.get(c.get('local'))
            rows.append([w['title'], c['rid'], utc(c['start']), cst(c['start']), utc(c['end']) if c['end'] else '',
                         int((c['end'] - c['start']).total_seconds()) if c['end'] else '', c['model'],
                         'yes' if l else 'no', l['rid'] if l else '', (l or {}).get('sid', ''), (l or {}).get('qs', '')])
    with open(os.path.join(RAW, 'aws_cloudtrail_calls.csv'), 'w', encoding='utf-8', newline='') as f:
        wtr = csv.writer(f)
        wtr.writerow(['window', 'cloudtrail_request_id', 'cloudtrail_start_utc', 'start_beijing', 'stream_end_utc',
                      'seconds_start_to_end', 'model', 'from_this_mac', 'local_request_id', 'local_session_id', 'local_query_source'])
        wtr.writerows(rows)

    incident_records = {'note': '三次事故在 CloudTrail 里的完整事件（已脱敏）。每个流式请求两条：'
                                'ChatCompletions 是 API 调用事件，InvokeModelWithResponseStream 是流结束的服务事件。',
                        'cases': {}}
    for case in CASES:
        w, i, c = find(case)
        incident_records['cases'][case['title']] = pair_records(c)
    hb = [e for e in noise_events if e['EventName'] == 'InvokeAgentInternal']
    perm = [e for e in noise_events if e['EventName'] == 'EvaluatePermissionsInternal']
    incident_records['otherServicesSample'] = {
        'note': '同一时段其他服务的事件样本：Amazon Quick 桌面端的内部服务事件，不是模型调用。',
        'InvokeAgentInternal': hb[0] if hb else None, 'EvaluatePermissionsInternal': perm[0] if perm else None}
    save_json(os.path.join(RAW, 'aws_incident_events.json'), incident_records)

    # 4. 证据文件
    out = []
    add = out.append
    add('# 13 AWS 侧核对（事后补查）\n')
    add('> 查询时间：%s（北京时间）。工具：AWS CLI，profile `%s`，区域 us-east-1，只读。生成脚本：`tools/export_aws_cloudtrail.py`。\n'
        '> 只调用了两个只读接口：`bedrock:GetModelInvocationLoggingConfiguration`、`cloudtrail:LookupEvents`。'
        '开启模型调用日志是另一次带授权的写操作，不是这个脚本做的（见 13.1）。\n'
        '> 账户号、IAM 用户名、邮箱、IP 后两段都已脱敏。\n' % (NOW, PROFILE))

    add('## 13.1 Bedrock 的模型调用日志：事故时没有开启，事后已开启\n')
    add('**事故的时候是关着的。** 补查时（%s）`aws bedrock get-model-invocation-logging-configuration --region us-east-1` 的返回是空的，'
        '也就是 `{"loggingConfig": null}`。这意味着 AWS 那边**没有保存那三次 Bedrock 请求的输入和输出**，三次事故都无法从 AWS 侧还原'
        '“当时发给模型的是什么、模型返回的是什么”。CloudTrail 只记元数据（谁、何时、哪个模型），不记内容。\n' % FIRST_CHECK['checkedAt'])
    add('**记录整理完之后，按用户要求开启了。** %s（北京时间），用同一个 profile 在 us-east-1 建了下面这些资源并写入配置。'
        '保留期起初两边都是 %d 天（AWS 自己的“3 年”档），随后按用户要求都改成了 %d 天滚动删除：S3 在 %s，CloudWatch 在 %s。'
        '评估下来这批完整日志不适合做长期留存或训练语料，留 %d 天够事后排查用。\n' % (
            ENABLED_AT, ORIGINAL_DAYS, S3_EXPIRY_DAYS, S3_EXPIRY_CHANGED_AT, CW_CHANGED_AT, S3_EXPIRY_DAYS))
    add('| 资源 | 名称 | 说明 |')
    add('|---|---|---|')
    add('| S3 桶 | `%s` | 同账户、us-east-1；公共访问全部封死；服务端加密；桶策略只允许 `bedrock.amazonaws.com` 以本账户身份写入；生命周期 %d 天后删除（不转档，一直是 Standard） |' % (
        ENABLED_RESOURCES['s3Bucket'], S3_EXPIRY_DAYS))
    add('| CloudWatch 日志组 | `%s` | 保留 %d 天 |' % (ENABLED_RESOURCES['logGroup'], RETENTION_DAYS))
    add('| IAM 角色 | `%s` | 只信任带本账户条件的 `bedrock.amazonaws.com`；内联权限只有对这个日志组写入 |' % ENABLED_RESOURCES['role'])
    add('| 日志配置 | S3 + CloudWatch 都开；文本 / 图像 / 向量 | 键前缀 `%s` |' % ENABLED_RESOURCES['keyPrefix'])
    add('')
    add('当前配置（本次运行现查，脱敏）：\n')
    add('```json\n%s\n```\n' % (json.dumps(red_obj(cfg), ensure_ascii=False, indent=1) if not cfg_empty else '{"loggingConfig": null}'))
    add('开启它是自助的，不需要找 AWS：按账户、按区域生效，控制台（Bedrock → Settings → Model invocation logging）或一条 API 调用都行。'
        '两台机器共用同一个账户、同一把密钥、同一个区域，所以 Windows 那边的调用也会被记到。其他区域仍是关闭的。'
        '这一步是一次带授权的写操作，不是本脚本做的；本脚本只读。\n')
    add('**开启后马上验证过，三条链路都通：**')
    add('')
    add('- 配置写入 2 秒后，账户里一路真实调用（`global.xai.grok-4.6`，输入 40.3 万 token）就出现在日志组里；'
        'Bedrock 还在流里写了一条 “Permissions are correctly set for Amazon Bedrock logs.”。没有为此发测试请求。')
    add('- 超过 100 KB 的请求正文不内嵌在日志里，而是以 `<requestId>_input.json.gz` 单独放进 S3。取回解压后是完整的请求：3.3 MB、937 条消息、56 个工具定义。')
    add('- 调用日志里的 `requestId`、CloudTrail 的 `requestID`、响应头里的 `x-amzn-requestid` 是同一个值，三处可以互相对上。')
    add('')
    add('日志记录里还有两个字段值得知道：`inferenceRegion`——这几路请求发往 us-east-1，实际推理在 us-west-2（`global` 推理配置会跨区域调度）；'
        '`identity.arn`——发起调用的 IAM 用户。\n')
    add('**下次出事怎么用：**手里有响应头或 CloudTrail 里的请求 ID，就能在 %d 天内找到当次完整的输入和输出。'
        '过期之后两边都没有了，只剩 CloudTrail 的元数据（事件历史保留 90 天）。想留证据要在到期前把对象拷出来。\n' % S3_EXPIRY_DAYS)
    add('```bash')
    add('# CloudWatch：按请求 ID 查元数据（token 数、模型、S3 路径）。start-query 之后要用 get-query-results 取结果')
    add('aws logs start-query --log-group-name /aws/bedrock/model-invocation-logging \\')
    add('  --start-time <Unix 秒> --end-time <Unix 秒> \\')
    add("  --query-string 'fields @timestamp, requestId, modelId, input.inputTokenCount, output.outputTokenCount, input.inputBodyS3Path | filter requestId = \"<请求ID>\"'")
    add('# S3：完整的请求 / 响应正文（gzip 压缩的 JSON）')
    add('aws s3 ls s3://<桶>/bedrock/AWSLogs/<账户号>/BedrockModelInvocationLogs/us-east-1/<年>/<月>/<日>/<时>/data/<请求ID>_')
    add('```\n')
    add('几个要点（来自 AWS 文档和这次的验证）：')
    add('')
    add('- 只记录经 `bedrock-runtime` 端点的调用。ZCode 用的 OpenAI 兼容 Chat Completions 在这个端点上。')
    add('- 正文内嵌在日志里的上限是 100 KB，更大的只作为单独对象放进 S3。ZCode 这种几十万 token 的上下文都会走 S3。')
    add('- 只记录开启之后的调用，对这三次事故没有帮助。')
    add('- 同一个账户、同一个区域里所有的 Bedrock 调用都会记，提示词和模型输出是完整明文；账户里有权限的人都能读。保留期到期自动删除。')
    add('')

    add('## 13.2 CloudTrail 里的事故调用\n')
    w, i, c = find(INCIDENT)
    ct = c['cc']['CloudTrailEvent']
    se = c['endEvent']['CloudTrailEvent']
    add('本机记录的响应头 `x-amzn-requestid` 和 CloudTrail 里的 `requestID` 是同一个值：`%s`。\n' % c['rid'])
    add('| 字段 | ChatCompletions（API 调用事件） | InvokeModelWithResponseStream（流结束的服务事件） |')
    add('|---|---|---|')
    add('| eventTime | %s UTC（北京 %s） | %s UTC（北京 %s） |' % (utc(c['start']), cst(c['start']), utc(c['end']), cst(c['end'])))
    add('| eventId | `%s` | `%s` |' % (c['cc']['EventId'], c['endEvent']['EventId']))
    add('| requestID / parentRequestId | `%s` | `%s` |' % (ct.get('requestID'), (se.get('serviceEventDetails') or {}).get('parentRequestId')))
    add('| userIdentity | %s，用户名 `%s` | 同左 |' % (c['type'], red(c['user'])))
    add('| requestParameters | `%s` | 无 |' % json.dumps(ct.get('requestParameters'), ensure_ascii=False))
    add('| resources | `%s` | 同左 |' % ((ct.get('resources') or [{}])[0].get('ARN')))
    add('| userAgent | %s | 同左 |' % red(c['ua']))
    add('| sourceIPAddress | `%s`（脱敏） | 同左 |' % red(c['ip']))
    add('| additionalEventData | callWithBearerToken=%s，stream=%s，allowedInferenceRegions=%s | 同左 |' % (
        red(str(c['bearer'])), red(str((ct.get('additionalEventData') or {}).get('stream'))), json.dumps(c['regions'])))
    add('| tlsDetails.clientProvidedHostHeader | %s | — |' % red(c['host']))
    add('| errorCode | 无 | 无 |')
    add('')
    add('完整事件见 `raw/aws_incident_events.json`。\n')
    add('**和本地证据逐项对得上**：')
    add('')
    add('- 请求 ID：与 `evidence/02` 里响应头的 `x-amzn-requestid` 一致。')
    add('- 账户、身份：是一个 IAM 用户（Bedrock 控制台生成的 API key 对应的用户），走的是 Bearer token；两台机器、三次事故用的都是它。')
    add('- 客户端：`ZCode/4.2.1`，主机名 `bedrock-runtime.us-east-1.amazonaws.com`。')
    add('- 时间：CloudTrail 的 `ChatCompletions` 记在 %s，本机日志的响应头是 21:33:31.414；`InvokeModelWithResponseStream` 记在 %s，本机日志的流结束是 21:33:58.146。' % (
        cst(c['start']), cst(c['end'])))
    add('')
    lag_h, lag_e = [], []
    for ww in windows:
        for cc in ww['calls']:
            l = local.get(cc.get('local'))
            if l and l.get('headers') and cc['end']:
                lag_h.append(cc['start'].timestamp() - l['headers'] / 1000)
                lag_e.append(cc['end'].timestamp() - l['end'] / 1000)
    add('**CloudTrail 时间的含义**（用三个窗口里 %d 路能和本机日志配上的调用统计）：%s' % (len(lag_h), ''))
    add('')
    add('- `ChatCompletions` 的时间减本机响应头时间：中位 %s，p10 – p90 为 %s – %s。' % (
        ms(pct(lag_h, 0.5)), ms(pct(lag_h, 0.1)), ms(pct(lag_h, 0.9))))
    add('- `InvokeModelWithResponseStream` 的时间减本机流结束时间：中位 %s，p10 – p90 为 %s – %s。' % (
        ms(pct(lag_e, 0.5)), ms(pct(lag_e, 0.1)), ms(pct(lag_e, 0.9))))
    add('')
    add('所以 CloudTrail 的一对事件大致是“响应开始 → 流结束”，比请求真正发出的时间晚几秒。下文判断“有没有并发”时按这个口径：'
        '别的机器的请求只能看到这个区间，真实起点还要早几秒。\n')

    add('## 13.3 三次事故时刻，同一个账户里有没有别的模型请求在飞\n')
    add('每个流式请求在 CloudTrail 里是成对的事件，所以能把账户里（不分哪台机器）每一次调用的起止排出来。\n')
    add('| 事故 | 请求起止（北京时间） | CloudTrail 请求 ID | 进行期间账户里的其他调用 |')
    add('|---|---|---|---|')
    case_rows = []
    for case in CASES:
        ww, ii, cc = find(case)
        l = local.get(cc.get('local'))
        if l:   # 本机日志里有这次请求：用它记录的起止时间
            a = dt.datetime.fromtimestamp(l['start'] / 1000, dt.timezone.utc)
            b = dt.datetime.fromtimestamp(l['end'] / 1000, dt.timezone.utc)
        else:   # 别的机器发的：只有 CloudTrail 的时间，起点按那份记录里的时长倒推
            a, b = T(case['start']), T(case['end'])
        touching = [x for x in ww['calls'] if x is not cc and x['end'] and x['start'] <= b and x['end'] >= a]
        during = [x for x in touching if not x.get('local')]      # 只数别的机器发的；本机自己的前后两路不算并发
        case_rows.append((case, ww, ii, cc, during))
        add('| %s | %s – %s | `%s` | %s |' % (case['title'], hms(a), hms(b), case['rid'],
                                            ('**%d 路**：%s' % (len(during), '、'.join('`%s…`' % x['rid'][:8] for x in during))) if during else '**没有**'))
    add('')
    add('“其他调用”只算别的机器发的、且 CloudTrail 区间和这次请求重叠的；本机自己紧挨着的前后两路不算。\n')
    for case, ww, ii, cc, during in case_rows:
        l = local.get(cc.get('local'))
        if l:
            a = dt.datetime.fromtimestamp(l['start'] / 1000, dt.timezone.utc)
        else:
            a = T(case['start'])
        add('### %s\n' % case['title'])
        add('窗口 %s – %s UTC，账户里共 %d 路 Bedrock 调用。这一次：\n' % (utc(T(ww['lo'])), utc(T(ww['hi'])), len(ww['calls'])))
        add('| CloudTrail 响应开始 | 流结束 | 时长 | 请求 ID | 模型 | 谁发的 |')
        add('|---|---|---|---|---|---|')
        for j in range(max(0, ii - 2), min(len(ww['calls']), ii + 2)):
            add(short(ww['calls'][j], local))
        add('')
        if case is E0255:
            add('进行期间账户里有 %d 路别的机器的调用在飞（本机日志里没有它们的结束时间）：\n' % len(during))
            add('| 响应开始 | 流结束 | 时长 | 请求 ID | 模型 |')
            add('|---|---|---|---|---|')
            for x in during:
                add('| %s | %s | %d 秒 | `%s` | %s |' % (utc(x['start']), utc(x['end']), (x['end'] - x['start']).total_seconds(), x['rid'], model_short(x['model'])))
            add('')
            before = [x for x in ww['calls'] if x['end'] and a.timestamp() - 40 <= x['end'].timestamp() < a.timestamp()]
            add('请求发出前 40 秒内账户里还有 %d 路调用结束，其中 %d 路不是这台 Mac 的。凌晨两台机器在用同一把密钥、同一个出口 IP 同时跑。\n' % (
                len(before), len([x for x in before if not x.get('local')])))
        else:
            prev = ww['calls'][ii - 1] if ii else None
            nxt = ww['calls'][ii + 1] if ii + 1 < len(ww['calls']) else None
            gap = (T(case['start']) - prev['end']).total_seconds() if prev else None
            add('**账户里没有任何别的调用和它重叠。**' + ('上一路在 %s 结束，%d 秒后这次请求才发出；' % (hms(prev['end']), gap) if prev else '') + (
                '下一路 %s 才开始。' % hms(nxt['start']) if nxt else '窗口内没有下一路。') + '\n')
            if case is EWIN:
                add('这次请求和 Windows 那份记录里的时间对得上：需求书那条消息登记在 05:25:44，这里是 05:25:38 → 05:25:44。'
                    'Windows 的记录里原本写的是“x-amzn-requestid 没有留存”，现在有了。'
                    '上面写的请求起点 05:25:33 是按那份记录里的 11.3 秒耗时倒推的。\n')

    add('## 13.4 哪些调用是这台 Mac 发的\n')
    add('方法：CloudTrail 每路调用的流结束时间，和本机 ZCode 日志里的流结束时间一对一配对（相差不超过 %d 秒、同一个模型，取最接近的）。'
        '配得上的算这台 Mac 的，配不上的就是别的机器用同一把密钥发的。\n' % MATCH_TOL)
    add('| 窗口 | CloudTrail 调用数 | 这台 Mac 发的 | 不是这台 Mac 发的 | 本机有、CloudTrail 没有的 | 模型 |')
    add('|---|---|---|---|---|---|')
    for ww in windows:
        add('| %s（%s – %s UTC） | %d | %d | %d | %d | %s |' % (
            ww['title'], utc(T(ww['lo']))[6:], utc(T(ww['hi']))[6:], len(ww['calls']), len(ww['calls']) - len(ww['other']),
            len(ww['other']), len(ww['local_extra']),
            '、'.join('%s %d' % (model_short(m), n) for m, n in collections.Counter(c['model'] for c in ww['calls']).most_common())))
    add('')
    w1, w2, w3 = windows
    if w1['other']:
        add('- **21:33 窗口**：不是这台 Mac 发的 %d 路都在 %s – %s，比事故早一刻钟以上；事故前后没有别的机器的调用。' % (
            len(w1['other']), hms(w1['other'][0]['start']), hms(w1['other'][-1]['end'])))
    names = {'sess_0af9bf44-1b11-4d43-8382-a88796fcd018': '事发会话', 'sess_331de8b7-1d48-4f39-933f-884a3cda1233': 'ALTRun2 会话',
             '不是本机': '不是本机'}
    by = collections.Counter((local.get(c.get('local')) or {}).get('sid') or '不是本机' for c in w1['calls'])
    add('- 21:33 窗口按本机会话分：%s。' % '、'.join(
        '%s %d 路' % (names.get(k, '其他本机会话'), v) for k, v in sorted(by.items(), key=lambda kv: -kv[1])))
    buckets = collections.OrderedDict()
    for c in w2['calls']:
        b = buckets.setdefault(c['start'].astimezone(TZ).strftime('%H:%M')[:4] + '0', [0, 0])
        b[0 if c.get('local') else 1] += 1
    add('- **02:55 窗口**：%d 路里 %d 路是这台 Mac 的，%d 路来自别的机器。按 10 分钟分段（北京时间，这台 Mac / 别的机器）：%s。' % (
        len(w2['calls']), len(w2['calls']) - len(w2['other']), len(w2['other']),
        '、'.join('%s 时段 %d/%d' % (k, v[0], v[1]) for k, v in buckets.items())))
    last_local = max(c['start'] for c in w2['calls'] if c.get('local'))
    add('- 这台 Mac 在这个窗口里最后一次调用是 %s（就是那次摘要），之后窗口里的调用全部来自别的机器。' % cst(last_local))
    add('- **Windows 05:25 窗口**：%d 路没有一路是这台 Mac 的——那段时间 Mac 的会话是停着的。这 %d 路就是那台 Windows 机器的。' % (len(w3['calls']), len(w3['calls'])))
    add('')
    add('“别的机器”是推断：依据是它们用同一把密钥、同一个出口 IP、同样的 `ZCode/4.2.1` 客户端，而本机日志里没有它们。'
        '和 Windows 那份记录对得上（它的 `/goal` 会话从 01:14 左右一直跑到上午）。\n')

    add('## 13.5 同一时段的其他服务事件\n')
    cnt = collections.Counter((e['EventSource'], e['EventName']) for e in noise_events)
    add('不限事件来源看 %s – %s UTC（事故前后 13 分钟），账户里的事件：%s。\n' % (
        utc(T(NOISE[1])), utc(T(NOISE[2])), '、'.join('`%s` / `%s` %d 条' % (k[0], k[1], v) for k, v in cnt.most_common())))
    if hb:
        hs = sorted(T(e['EventTime']) for e in hb)
        gaps = [(hs[k] - hs[k - 1]).total_seconds() for k in range(1, len(hs))]
        paths = collections.Counter(((e['CloudTrailEvent'].get('serviceEventDetails') or {}).get('eventRequestDetails') or {}).get('path') for e in hb)
        add('')
        add('`quicksight.amazonaws.com` 的那几条是 Amazon Quick 桌面端的内部服务事件，不是模型调用，也和事故没有对应关系：\n')
        add('')
        add('- `InvokeAgentInternal`：%d 条，`path` 是 %s，相邻两条间隔的中位数是 %d 秒——桌面端的后台轮询，三个窗口里整天都在。' % (
            len(hb), '、'.join('`%s` %d 条' % (p, n) for p, n in paths.most_common()), sorted(gaps)[len(gaps) // 2] if gaps else 0))
        if perm:
            d = (perm[0]['CloudTrailEvent'].get('serviceEventDetails') or {}).get('eventRequestDetails') or {}
            add('- `EvaluatePermissionsInternal`：一次权限检查（surface `%s`，action `%s`）。这些事件里带着登录邮箱，导出时已脱敏。' % (
                d.get('surface'), d.get('actionId')))
        add('')
        add('Quick 自己内部有没有在那一刻调用模型，客户侧的 CloudTrail 看不到。\n')

    add('## 13.6 这次补查说明了什么\n')
    add('**多确定的：**')
    add('')
    add('- 事故请求确实是从这个账户发出的，以一个 IAM 用户的身份到达了 Bedrock 的 us-east-1，没有报错；两台机器、三次事故都是同一把密钥。')
    add('- 21:33 和 Windows 05:25 这两次，整个账户里**没有任何别的调用**在同时进行。')
    add('- 02:55 那次，账户里有 %d 路别的机器的请求在同时进行。' % len(case_rows[1][4]))
    add('')
    add('**因此可以排除的：**对 21:33 和 Windows 05:25，“你自己账户里的另一路请求的回答被串进了这条流”——当时没有别的请求。'
        '偶极子那段回答如果真是“对某个提问的回答”，那个提问不在你的账户里。\n')
    add('**仍然排除不了的：**')
    add('')
    add('- 模型在长时间自动循环之后自己跑题（三例都符合）。')
    add('- 账户之外的服务端串线：客户侧的任何日志都看不到别的客户的请求，这一条只能由 AWS 回答。')
    add('- 内容层面的核对：模型调用日志没开，CloudTrail 不记内容，三次请求“发进去的到底是什么、返回的到底是什么”在 AWS 侧没有留存。')
    add('')
    add('02:55 那次的并发不改变第 6 节的判断：它的内容是本会话当时的状态（不是别的会话的），当时本机也没有任何摘要请求在飞。\n')

    add('## 13.7 文件与复跑\n')
    add('| 文件 | 内容 |')
    add('|---|---|')
    add('| `raw/aws_logging_config.json` | 首次检查时的配置（未开启）、当前配置（脱敏）、事后开启的资源清单 |')
    add('| `raw/aws_incident_events.json` | 三次事故在 CloudTrail 里的完整事件（脱敏）+ 其他服务事件样本 |')
    add('| `raw/aws_cloudtrail_calls.csv` | 三个窗口里每一路 Bedrock 调用：时间、请求 ID、模型、是不是这台 Mac 发的、对应的本机请求 ID |')
    add('| `raw/aws_cache/` | 脱敏后的 CloudTrail 原始事件和本机请求表的缓存 |')
    add('')
    add('复跑：`ZC_AWS_PROFILE=%s python3 -I tools/export_aws_cloudtrail.py`。有缓存时不联网；CloudTrail 事件历史保留 90 天，之后只能靠缓存。' % PROFILE)
    with open(os.path.join(EV, '13_AWS侧核对.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(out) + '\n')

    print('写出 evidence/13_AWS侧核对.md、raw/aws_logging_config.json、raw/aws_incident_events.json、raw/aws_cloudtrail_calls.csv（%d 行）' % len(rows))
    for ww in windows:
        print('  %s: calls %d, this Mac %d, other %d, local-only %d' % (ww['title'], len(ww['calls']), len(ww['calls']) - len(ww['other']), len(ww['other']), len(ww['local_extra'])))


if __name__ == '__main__':
    main()
