# 13 AWS 侧核对（事后补查）

> 查询时间：2026-12-29 00:59:55（北京时间）。工具：AWS CLI，profile `ops`，区域 us-east-1，只读。生成脚本：`tools/export_aws_cloudtrail.py`。
> 只调用了两个只读接口：`bedrock:GetModelInvocationLoggingConfiguration`、`cloudtrail:LookupEvents`。开启模型调用日志是另一次带授权的写操作，不是这个脚本做的（见 13.1）。
> 账户号、IAM 用户名、邮箱、IP 后两段都已脱敏。

## 13.1 Bedrock 的模型调用日志：事故时没有开启，事后已开启

**事故的时候是关着的。** 补查时（2026-12-28 23:48:18）`aws bedrock get-model-invocation-logging-configuration --region us-east-1` 的返回是空的，也就是 `{"loggingConfig": null}`。这意味着 AWS 那边**没有保存那三次 Bedrock 请求的输入和输出**，三次事故都无法从 AWS 侧还原“当时发给模型的是什么、模型返回的是什么”。CloudTrail 只记元数据（谁、何时、哪个模型），不记内容。

**记录整理完之后，按用户要求开启了。** 2026-12-29 00:03:04（北京时间），用同一个 profile 在 us-east-1 建了下面这些资源并写入配置。保留期起初两边都是 1096 天（AWS 自己的“3 年”档），随后按用户要求都改成了 30 天滚动删除：S3 在 2026-12-29 00:54:58，CloudWatch 在 2026-12-29 00:58:53。评估下来这批完整日志不适合做长期留存或训练语料，留 30 天够事后排查用。

| 资源 | 名称 | 说明 |
|---|---|---|
| S3 桶 | `bedrock-invocation-logs-<acct>-us-east-1` | 同账户、us-east-1；公共访问全部封死；服务端加密；桶策略只允许 `bedrock.amazonaws.com` 以本账户身份写入；生命周期 30 天后删除（不转档，一直是 Standard） |
| CloudWatch 日志组 | `/aws/bedrock/model-invocation-logging` | 保留 30 天 |
| IAM 角色 | `bedrock-model-invocation-logging-cw` | 只信任带本账户条件的 `bedrock.amazonaws.com`；内联权限只有对这个日志组写入 |
| 日志配置 | S3 + CloudWatch 都开；文本 / 图像 / 向量 | 键前缀 `bedrock` |

当前配置（本次运行现查，脱敏）：

```json
{
 "loggingConfig": {
  "cloudWatchConfig": {
   "logGroupName": "/aws/bedrock/model-invocation-logging",
   "roleArn": "arn:aws:iam::<acct>:role/bedrock-model-invocation-logging-cw",
   "largeDataDeliveryS3Config": {
    "bucketName": "bedrock-invocation-logs-<acct>-us-east-1",
    "keyPrefix": "bedrock"
   }
  },
  "s3Config": {
   "bucketName": "bedrock-invocation-logs-<acct>-us-east-1",
   "keyPrefix": "bedrock"
  },
  "textDataDeliveryEnabled": true,
  "imageDataDeliveryEnabled": true,
  "embeddingDataDeliveryEnabled": true,
  "videoDataDeliveryEnabled": true
 }
}
```

开启它是自助的，不需要找 AWS：按账户、按区域生效，控制台（Bedrock → Settings → Model invocation logging）或一条 API 调用都行。两台机器共用同一个账户、同一把密钥、同一个区域，所以 Windows 那边的调用也会被记到。其他区域仍是关闭的。这一步是一次带授权的写操作，不是本脚本做的；本脚本只读。

**开启后马上验证过，三条链路都通：**

- 配置写入 2 秒后，账户里一路真实调用（`global.xai.grok-4.6`，输入 40.3 万 token）就出现在日志组里；Bedrock 还在流里写了一条 “Permissions are correctly set for Amazon Bedrock logs.”。没有为此发测试请求。
- 超过 100 KB 的请求正文不内嵌在日志里，而是以 `<requestId>_input.json.gz` 单独放进 S3。取回解压后是完整的请求：3.3 MB、937 条消息、56 个工具定义。
- 调用日志里的 `requestId`、CloudTrail 的 `requestID`、响应头里的 `x-amzn-requestid` 是同一个值，三处可以互相对上。

日志记录里还有两个字段值得知道：`inferenceRegion`——这几路请求发往 us-east-1，实际推理在 us-west-2（`global` 推理配置会跨区域调度）；`identity.arn`——发起调用的 IAM 用户。

**下次出事怎么用：**手里有响应头或 CloudTrail 里的请求 ID，就能在 30 天内找到当次完整的输入和输出。过期之后两边都没有了，只剩 CloudTrail 的元数据（事件历史保留 90 天）。想留证据要在到期前把对象拷出来。

```bash
# CloudWatch：按请求 ID 查元数据（token 数、模型、S3 路径）。start-query 之后要用 get-query-results 取结果
aws logs start-query --log-group-name /aws/bedrock/model-invocation-logging \
  --start-time <Unix 秒> --end-time <Unix 秒> \
  --query-string 'fields @timestamp, requestId, modelId, input.inputTokenCount, output.outputTokenCount, input.inputBodyS3Path | filter requestId = "<请求ID>"'
# S3：完整的请求 / 响应正文（gzip 压缩的 JSON）
aws s3 ls s3://<桶>/bedrock/AWSLogs/<账户号>/BedrockModelInvocationLogs/us-east-1/<年>/<月>/<日>/<时>/data/<请求ID>_
```

几个要点（来自 AWS 文档和这次的验证）：

- 只记录经 `bedrock-runtime` 端点的调用。ZCode 用的 OpenAI 兼容 Chat Completions 在这个端点上。
- 正文内嵌在日志里的上限是 100 KB，更大的只作为单独对象放进 S3。ZCode 这种几十万 token 的上下文都会走 S3。
- 只记录开启之后的调用，对这三次事故没有帮助。
- 同一个账户、同一个区域里所有的 Bedrock 调用都会记，提示词和模型输出是完整明文；账户里有权限的人都能读。保留期到期自动删除。

## 13.2 CloudTrail 里的事故调用

本机记录的响应头 `x-amzn-requestid` 和 CloudTrail 里的 `requestID` 是同一个值：`13f742a3-0f3c-4327-a62c-94f7fd034dc2`。

| 字段 | ChatCompletions（API 调用事件） | InvokeModelWithResponseStream（流结束的服务事件） |
|---|---|---|
| eventTime | 12-28 13:33:31 UTC（北京 12-28 21:33:31） | 12-28 13:33:57 UTC（北京 12-28 21:33:57） |
| eventId | `715949a0-5053-49eb-8472-10360a7217ef` | `7cbaba5e-ccd0-4bd6-ab46-690fdfc8bf57` |
| requestID / parentRequestId | `13f742a3-0f3c-4327-a62c-94f7fd034dc2` | `13f742a3-0f3c-4327-a62c-94f7fd034dc2` |
| userIdentity | IAMUser，用户名 `BedrockAPIKey-****` | 同左 |
| requestParameters | `{"modelId": "global.amazon.ergo-1.0"}` | 无 |
| resources | `arn:aws:bedrock:us-east-1::foundation-model/amazon.ergo-1.0` | 同左 |
| userAgent | ZCode/4.2.1 ai-sdk/provider-utils/4.0.39 runtime/node.js/24 | 同左 |
| sourceIPAddress | `{ip}#04`（脱敏） | 同左 |
| additionalEventData | callWithBearerToken=True，stream=True，allowedInferenceRegions=["*"] | 同左 |
| tlsDetails.clientProvidedHostHeader | bedrock-runtime.us-east-1.amazonaws.com | — |
| errorCode | 无 | 无 |

完整事件见 `raw/aws_incident_events.json`。

**和本地证据逐项对得上**：

- 请求 ID：与 `evidence/02` 里响应头的 `x-amzn-requestid` 一致。
- 账户、身份：是一个 IAM 用户（Bedrock 控制台生成的 API key 对应的用户），走的是 Bearer token；两台机器、三次事故用的都是它。
- 客户端：`ZCode/4.2.1`，主机名 `bedrock-runtime.us-east-1.amazonaws.com`。
- 时间：CloudTrail 的 `ChatCompletions` 记在 12-28 21:33:31，本机日志的响应头是 21:33:31.414；`InvokeModelWithResponseStream` 记在 12-28 21:33:57，本机日志的流结束是 21:33:58.146。

**CloudTrail 时间的含义**（用三个窗口里 268 路能和本机日志配上的调用统计）：

- `ChatCompletions` 的时间减本机响应头时间：中位 -0.5 秒，p10 – p90 为 -1.0 秒 – -0.2 秒。
- `InvokeModelWithResponseStream` 的时间减本机流结束时间：中位 -0.6 秒，p10 – p90 为 -1.0 秒 – -0.1 秒。

所以 CloudTrail 的一对事件大致是“响应开始 → 流结束”，比请求真正发出的时间晚几秒。下文判断“有没有并发”时按这个口径：别的机器的请求只能看到这个区间，真实起点还要早几秒。

## 13.3 三次事故时刻，同一个账户里有没有别的模型请求在飞

每个流式请求在 CloudTrail 里是成对的事件，所以能把账户里（不分哪台机器）每一次调用的起止排出来。

| 事故 | 请求起止（北京时间） | CloudTrail 请求 ID | 进行期间账户里的其他调用 |
|---|---|---|---|
| Mac 21:33 偶极子回答 | 21:33:24 – 21:33:58 | `13f742a3-0f3c-4327-a62c-94f7fd034dc2` | **没有** |
| Mac 02:55 对话摘要 | 02:55:11 – 02:55:33 | `e208f3ec-9cfb-4bf8-b19c-60edc9675d14` | **3 路**：`8cedadd6…`、`51dce568…`、`412848f5…` |
| Windows 05:25 LanBox 需求书 | 05:25:33 – 05:25:44 | `1b938c54-2011-403b-917b-5c50c36975cc` | **没有** |

“其他调用”只算别的机器发的、且 CloudTrail 区间和这次请求重叠的；本机自己紧挨着的前后两路不算。

### Mac 21:33 偶极子回答

窗口 12-28 13:10:00 – 12-28 13:40:00 UTC，账户里共 134 路 Bedrock 调用。这一次：

| CloudTrail 响应开始 | 流结束 | 时长 | 请求 ID | 模型 | 谁发的 |
|---|---|---|---|---|---|
| 12-28 13:31:57 | 12-28 13:32:03 | 6 秒 | `f29ceab1-e9d4-4690-a354-851a142b98d9` | ergo-1.0 | 本机 `d29253ff…` |
| 12-28 13:32:06 | 12-28 13:32:14 | 8 秒 | `06a6d116-79cf-4df2-ab6e-79fc5f732062` | ergo-1.0 | 本机 `d45db478…` |
| 12-28 13:33:31 | 12-28 13:33:57 | 26 秒 | `13f742a3-0f3c-4327-a62c-94f7fd034dc2` | ergo-1.0 | 本机 `9d165080…` |

**账户里没有任何别的调用和它重叠。**上一路在 21:32:14 结束，70 秒后这次请求才发出；窗口内没有下一路。

### Mac 02:55 对话摘要

窗口 12-27 18:29:00 – 12-27 19:11:00 UTC，账户里共 402 路 Bedrock 调用。这一次：

| CloudTrail 响应开始 | 流结束 | 时长 | 请求 ID | 模型 | 谁发的 |
|---|---|---|---|---|---|
| 12-27 18:55:07 | 12-27 18:55:18 | 11 秒 | `8cedadd6-ea49-4439-8ed5-5c7dc8d188ac` | ergo-1.0 | 不是本机 |
| 12-27 18:55:10 | 12-27 18:55:11 | 1 秒 | `ed312636-eaa0-4218-ba8b-789d26ae7c3e` | ergo-1.0 | 本机 `4d015251…` |
| 12-27 18:55:13 | 12-27 18:55:33 | 20 秒 | `e208f3ec-9cfb-4bf8-b19c-60edc9675d14` | ergo-1.0 | 本机 `6ab847e2…` |
| 12-27 18:55:20 | 12-27 18:55:20 | 0 秒 | `51dce568-3337-4f62-81e4-ec972ba36d0f` | ergo-1.0 | 不是本机 |

进行期间账户里有 3 路别的机器的调用在飞（本机日志里没有它们的结束时间）：

| 响应开始 | 流结束 | 时长 | 请求 ID | 模型 |
|---|---|---|---|---|
| 12-27 18:55:07 | 12-27 18:55:18 | 11 秒 | `8cedadd6-ea49-4439-8ed5-5c7dc8d188ac` | ergo-1.0 |
| 12-27 18:55:20 | 12-27 18:55:20 | 0 秒 | `51dce568-3337-4f62-81e4-ec972ba36d0f` | ergo-1.0 |
| 12-27 18:55:23 | 12-27 18:55:24 | 1 秒 | `412848f5-6cb4-40f4-acb2-f6bf77d402bc` | ergo-1.0 |

请求发出前 40 秒内账户里还有 11 路调用结束，其中 7 路不是这台 Mac 的。凌晨两台机器在用同一把密钥、同一个出口 IP 同时跑。

### Windows 05:25 LanBox 需求书

窗口 12-27 21:15:00 – 12-27 21:36:00 UTC，账户里共 62 路 Bedrock 调用。这一次：

| CloudTrail 响应开始 | 流结束 | 时长 | 请求 ID | 模型 | 谁发的 |
|---|---|---|---|---|---|
| 12-27 21:25:21 | 12-27 21:25:24 | 3 秒 | `18c92ede-8454-42b7-8cd6-37508fa3cded` | ergo-1.0 | 不是本机 |
| 12-27 21:25:30 | 12-27 21:25:32 | 2 秒 | `98a316ba-2aa5-4880-98d0-06e10bf10cca` | ergo-1.0 | 不是本机 |
| 12-27 21:25:38 | 12-27 21:25:44 | 6 秒 | `1b938c54-2011-403b-917b-5c50c36975cc` | ergo-1.0 | 不是本机 |
| 12-27 21:25:57 | 12-27 21:25:58 | 1 秒 | `726d7e66-c16c-47b9-bb9f-5338990570cb` | ergo-1.0 | 不是本机 |

**账户里没有任何别的调用和它重叠。**上一路在 05:25:32 结束，1 秒后这次请求才发出；下一路 05:25:57 才开始。

这次请求和 Windows 那份记录里的时间对得上：需求书那条消息登记在 05:25:44，这里是 05:25:38 → 05:25:44。Windows 的记录里原本写的是“x-amzn-requestid 没有留存”，现在有了。上面写的请求起点 05:25:33 是按那份记录里的 11.3 秒耗时倒推的。

## 13.4 哪些调用是这台 Mac 发的

方法：CloudTrail 每路调用的流结束时间，和本机 ZCode 日志里的流结束时间一对一配对（相差不超过 12 秒、同一个模型，取最接近的）。配得上的算这台 Mac 的，配不上的就是别的机器用同一把密钥发的。

| 窗口 | CloudTrail 调用数 | 这台 Mac 发的 | 不是这台 Mac 发的 | 本机有、CloudTrail 没有的 | 模型 |
|---|---|---|---|---|---|
| Mac 21:33（13:10:00 – 13:40:00 UTC） | 134 | 122 | 12 | 0 | ergo-1.0 104、grok-4.7 30 |
| Mac 02:55（18:29:00 – 19:11:00 UTC） | 402 | 146 | 256 | 0 | ergo-1.0 402 |
| Windows 05:25（21:15:00 – 21:36:00 UTC） | 62 | 0 | 62 | 0 | ergo-1.0 62 |

- **21:33 窗口**：不是这台 Mac 发的 12 路都在 21:15:26 – 21:17:57，比事故早一刻钟以上；事故前后没有别的机器的调用。
- 21:33 窗口按本机会话分：事发会话 92 路、ALTRun2 会话 30 路、不是本机 12 路。
- **02:55 窗口**：402 路里 146 路是这台 Mac 的，256 路来自别的机器。按 10 分钟分段（北京时间，这台 Mac / 别的机器）：02:20 时段 7/3、02:30 时段 45/57、02:40 时段 61/46、02:50 时段 33/74、03:00 时段 0/69、03:10 时段 0/7。
- 这台 Mac 在这个窗口里最后一次调用是 12-28 02:55:13（就是那次摘要），之后窗口里的调用全部来自别的机器。
- **Windows 05:25 窗口**：62 路没有一路是这台 Mac 的——那段时间 Mac 的会话是停着的。这 62 路就是那台 Windows 机器的。

“别的机器”是推断：依据是它们用同一把密钥、同一个出口 IP、同样的 `ZCode/4.2.1` 客户端，而本机日志里没有它们。和 Windows 那份记录对得上（它的 `/goal` 会话从 01:14 左右一直跑到上午）。

## 13.5 同一时段的其他服务事件

不限事件来源看 12-28 13:27:00 – 12-28 13:40:00 UTC（事故前后 13 分钟），账户里的事件：`quicksight.amazonaws.com` / `InvokeAgentInternal` 30 条、`bedrock.amazonaws.com` / `InvokeModelWithResponseStream` 20 条、`bedrock.amazonaws.com` / `ChatCompletions` 20 条、`quicksight.amazonaws.com` / `SearchTasks` 3 条、`quicksight.amazonaws.com` / `SearchActivities` 2 条、`quicksight.amazonaws.com` / `EvaluatePermissionsInternal` 1 条。


`quicksight.amazonaws.com` 的那几条是 Amazon Quick 桌面端的内部服务事件，不是模型调用，也和事故没有对应关系：


- `InvokeAgentInternal`：30 条，`path` 是 `local/metrics` 28 条、`api/mission-control/runs/count` 1 条、`graph/status` 1 条，相邻两条间隔的中位数是 30 秒——桌面端的后台轮询，三个窗口里整天都在。
- `EvaluatePermissionsInternal`：一次权限检查（surface `QUICK_WORK`，action `GetSchedule`）。这些事件里带着登录邮箱，导出时已脱敏。

Quick 自己内部有没有在那一刻调用模型，客户侧的 CloudTrail 看不到。

## 13.6 这次补查说明了什么

**多确定的：**

- 事故请求确实是从这个账户发出的，以一个 IAM 用户的身份到达了 Bedrock 的 us-east-1，没有报错；两台机器、三次事故都是同一把密钥。
- 21:33 和 Windows 05:25 这两次，整个账户里**没有任何别的调用**在同时进行。
- 02:55 那次，账户里有 3 路别的机器的请求在同时进行。

**因此可以排除的：**对 21:33 和 Windows 05:25，“你自己账户里的另一路请求的回答被串进了这条流”——当时没有别的请求。偶极子那段回答如果真是“对某个提问的回答”，那个提问不在你的账户里。

**仍然排除不了的：**

- 模型在长时间自动循环之后自己跑题（三例都符合）。
- 账户之外的服务端串线：客户侧的任何日志都看不到别的客户的请求，这一条只能由 AWS 回答。
- 内容层面的核对：模型调用日志没开，CloudTrail 不记内容，三次请求“发进去的到底是什么、返回的到底是什么”在 AWS 侧没有留存。

02:55 那次的并发不改变第 6 节的判断：它的内容是本会话当时的状态（不是别的会话的），当时本机也没有任何摘要请求在飞。

## 13.7 文件与复跑

| 文件 | 内容 |
|---|---|
| `raw/aws_logging_config.json` | 首次检查时的配置（未开启）、当前配置（脱敏）、事后开启的资源清单 |
| `raw/aws_incident_events.json` | 三次事故在 CloudTrail 里的完整事件（脱敏）+ 其他服务事件样本 |
| `raw/aws_cloudtrail_calls.csv` | 三个窗口里每一路 Bedrock 调用：时间、请求 ID、模型、是不是这台 Mac 发的、对应的本机请求 ID |
| `raw/aws_cache/` | 脱敏后的 CloudTrail 原始事件和本机请求表的缓存 |

复跑：`ZC_AWS_PROFILE=ops python3 -I tools/export_aws_cloudtrail.py`。有缓存时不联网；CloudTrail 事件历史保留 90 天，之后只能靠缓存。
