# 给 AI 编程助手的说明

本仓库收集 AI 编程助手在实际使用中出现的幻觉和答非所问事件。每次事件一个目录，保存证据和故障记录。仓库是公开的，所有内容入库前都要脱敏。

## 目录结构

```
README.md                    面向读者的文章：事件的发现和完整排查过程，可直接转成 docx 发布
images/                      README 的配图，由 tools/make_figures.py 生成
tools/
  make_figures.py            生成配图
  redact.py                  脱敏，原地改写文本文件
  check_publish.py           提交前检查
  publish_rules.json         redact.py 和 check_publish.py 共用的通用规则
.private/                    本地私有规则，不入库（见“脱敏”）
<日期>_<系统>_<工具>_<模型>_<关键词>/   每次事件一个目录，例如 20261228_win_zcode_ergo_lanbox
  README.md                  记录包说明：概要、目录结构、如何重新生成
  故障记录.md                 主报告
  evidence/                  证据文件
  tools/                     导出证据用的脚本
```

## 新增一次事件

1. 新建事件目录，命名按上面的格式。日期取事发当天，系统用 `win` / `mac` / `linux`，工具和模型用日志里的名字的简写，关键词取能认出这次事件的一个词。
2. 写导出脚本放在 `tools/` 下：只读打开数据源，输出到 `evidence/`。机器相关的路径用 `~`、环境变量或命令行参数传入，不在脚本里写真实路径或用户名。
3. 写 `故障记录.md`。第 0 节是 5W 表（时间、地点、对象、事件、原因），后面依次是背景、使用的模型、时间线、出事请求、原因分析（分“已确认”“未确认”）、影响、排查过程、改进项、证据索引、局限。每个事实都要能在 `evidence/` 中找到出处。
4. 写事件目录的 `README.md`：一段话概要、目录结构、如何重新生成。
5. 更新根目录 `README.md`：把这次事件写进文章，需要的话在 `tools/make_figures.py` 里加图并重新生成。
6. 运行 `python3 tools/redact.py`，再运行 `python3 tools/check_publish.py`，通过后再提交。

## 写法

- 故障记录和事件 README 按技术文档写：陈述事实，给出时间、数字、出处，不加修辞和评价。
- 根目录 README 是给读者看的文章，用第一人称平铺直叙。
- 两类文档都避免：“不是……而是……”句式、排比、大段加粗、“一句话总结”式的框、自问自答、给结论预告。
- 模型名称、服务商名称照日志原样写，不推测其真实身份。
- 不能确定的事写成“未确认”，并说明缺什么证据。模型事后对原因的自述不作为证据。

## 脱敏

- 通用规则在 `tools/publish_rules.json`：密钥格式、账户号、邮箱、公网 IP、家目录路径、全局指令文件正文等。
- 具体字符串（用户名、真名、用户 ID、工作目录）放在 `.private/redact_rules.json`，格式与示例：

  ```json
  {
    "replace": [
      {"literal": "/Users/<用户名>", "repl": "~"},
      {"literal": "<真名>", "repl": "{user}"}
    ],
    "forbid": ["<用户名>", "<真名>"]
  }
  ```

  `replace` 按顺序执行，大小写不敏感；`forbid` 里的词出现在任何待提交文件中，检查都不通过；可选的 `allow` 是正则列表，整行匹配的命中不报（例如本仓库的 GitHub 地址）。这个文件不入库。
- 占位符统一用 `~`、`%USERPROFILE%`、`D:\work`、`{user}`、`{user-id}`、`{ip}`、`<acct>`、`<iam-user>`、`<email>`。
- 用户的全局指令文件（AGENTS.md、CLAUDE.md 等）正文不入库，只保留“已移除”的标记。

## 未脱敏原件

每次事件导出后、运行 `redact.py` 之前，把导出结果（含 `evidence/raw/`）打成一个包，放在 `.private/originals/<事件目录名>.tar.gz`，只留本地。做法：把导出脚本的输出目录指到临时目录，打包后删掉临时目录。包里附一份 `说明.txt`，写明生成时间、命令和与仓库版本的差异。

## 不入库的内容

由 `.gitignore` 和 `check_publish.py` 共同把关：

- `.private/`，包括私有规则和未脱敏原件包。
- `*/evidence/raw/` 下导出脚本生成的原始数据（例外：`raw/aws_cache/`，CloudTrail 事件历史只保留 90 天，过期后无法重新生成）。
- 编译产物和二进制：exe、dll、.o、.ppu、.res 等。
- 单个文件超过 2MB。
- 能由仓库里的脚本完整重新生成、又不被文档引用的文件。文档里引用的图片和证据文件保留。

## pre-commit 钩子

```bash
ln -sf ../../tools/check_publish.py .git/hooks/pre-commit
chmod +x tools/check_publish.py
```
