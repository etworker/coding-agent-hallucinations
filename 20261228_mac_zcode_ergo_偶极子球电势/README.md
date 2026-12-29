# 偶极子球电势事件记录（Mac，2026-12-28）

2026-12-28 晚上，Mac 上一个 ZCode 会话里，用户问项目进展，模型在长回合末尾输出了一道物理选择题的解答。本目录是这次事件的证据和整理稿，同日凌晨 02:55 的一次同类事件也记录在这里。

同一天 Windows 上的同类事件见 `../20261228_win_zcode_ergo_lanbox/`，两边的对照见 `与Windows事件对照.md`。

## 主要文件

| 文件 | 内容 |
|---|---|
| `故障记录.md` | 主报告：概要（5W）、背景、模型、时间线、出事请求、题目来源排查、02:55 同类事件、故障定位、与 ALTRun2 会话的交叉核对、对照实验、影响、改进项、AWS 侧核查、证据索引、局限 |
| `与Windows事件对照.md` | 三次事件并排对照、共同条件、未能区分的部分、AWS 侧查询结果、定论所需 |
| `evidence/02_偶极子回复原文.md` | 回复逐字全文、消息登记信息、请求诊断、请求 ID |
| `evidence/13_AWS侧核对.md` | 模型调用日志配置、三次事件的 CloudTrail 记录、事发时账户内有无其他请求、各调用来自哪台机器 |

## 概要

用户 20:39 问“ALTEverything进展如何？”。模型连续执行 54 分钟正常工作后，在 21:33 的最后一次请求里没有汇报进展，输出了一段 621 字的物理选择题解答，这道题在对话中和本机上都不存在。客户端注入和本账户内其他请求串入已排除；模型自行跑题和账户外的服务端串线无法区分，因为 Bedrock 模型调用日志当时未开启。同日 02:55，同一会话、同一模型在相同条件下答非所问过一次。本次没有级联，用户 31 分钟后发现。

## 目录结构

```
故障记录.md                      主报告
与Windows事件对照.md             三次事件对照
README.md                        本文件
evidence/
  00_导出与说明.md                证据来源、生成方法、查不到的部分
  01_用户输入全文.md              用户全部 37 条输入
  02_偶极子回复原文.md            回复全文 + 消息登记信息 + 请求诊断 + 请求 ID
  03_事故回合逐轮记录.md          从提问到偶极子回复，248 条消息逐条
  04_事故请求的上下文尾部.md      回复之前模型最后收到的 12 条消息
  05_上下文核对_关键词检索.md     全库检索、格式来源检索、注入消息的类型
  06_本机磁盘检索.md              磁盘上这道题的副本都是事故后的复制
  07_凌晨0255同族事件.md          02:55 的摘要事件及其请求
  08_并发路径与跨会话核对.md      执行中的请求、模型用量、会话登记、两个会话的交叉
  09_模型用量与流形态.md          各模型用量、收尾回复清单、时延特征、流的块结构
  10_日志摘录.log                 两次事故请求的原始日志行
  11_对照实验.md                  两个对照会话
  12_核查过程.md                  15 步核查（静态文件）
  13_AWS侧核对.md                 AWS 侧补查
  rollout_excerpt/               原始收发记录被删除前读到的六份摘录 + 说明（静态文件）
  summaries/                     8 份压缩摘要全文
  raw/aws_cache/                 CloudTrail 查询结果的脱敏缓存
tools/
  export_evidence.py             生成 evidence/00 – 11、summaries/、raw/ 的脚本，只读 ZCode 数据库和日志
  export_aws_cloudtrail.py       生成 evidence/13 和 raw/aws_* 的脚本，只读查询 AWS
```

## 重新生成

```bash
python3 -I tools/export_evidence.py
python3 -I tools/export_aws_cloudtrail.py        # 默认使用 AWS profile ops，可用环境变量 ZC_AWS_PROFILE 修改
```

`export_evidence.py` 只读打开 `~/.zcode/cli/db/db.sqlite` 和 `~/.zcode/cli/log/zcode-2026-12-28.jsonl`，只覆盖自己生成的部分；`12_核查过程.md` 和 `rollout_excerpt/` 是静态文件，不会重新生成。会话总数这类数字会随 ZCode 继续使用而变化。除了 `evidence/` 下的文件，它还生成 `raw/` 下的结构化数据（消息、用量、关键词检索结果等），这些不入库。

`export_aws_cloudtrail.py` 只调用两个 AWS 只读接口（查询 Bedrock 调用日志配置、查询 CloudTrail）。`raw/aws_cache/` 存在时直接读缓存，不联网。CloudTrail 事件历史只保留 90 天，过期后只能依靠这份缓存，所以它入库。

导出完成后，在仓库根目录运行 `tools/redact.py` 和 `tools/check_publish.py`。重新生成的前提是 ZCode 本地数据还在。

## 数据留存情况

- ZCode 只为运行中的会话保留一份 model-io 文件（上限 64MB，每次请求只存最后 64 条消息），会话结束即删除。事发会话的那份在调查过程中被删除，已读到的内容在 `evidence/rollout_excerpt/`。
- 模型推理没有下发，也没有保存。
- AWS 侧当时没有内容：Bedrock 模型调用日志未开启，CloudTrail 只记元数据。
- 12-29 00:03 已在 us-east-1 开启模型调用日志（S3 和 CloudWatch，均保留 30 天、滚动删除）。

## ZCode 中保留的会话

调查时新建的两个对照会话，可以归档：

- `sess_ce7249db-81e6-4f7e-b5c9-48cea8da0cb4`（ergo-1.0）
- `sess_15a1207f-fd33-4c72-a069-6c021a039306`（grok-4.7）

调查本身在 `sess_877fce37-9901-4148-aba2-5603d5ec7c7b` 中完成；另一个调查会话 `sess_46d4607b-d9d8-445e-9c68-8b478fb0c47d` 由 ALTEverything 会话中的助手按用户要求创建。
