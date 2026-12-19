# Mini SWE Agent

[![Tests](https://github.com/ditto1501-oss/mini-swe-agent/actions/workflows/test.yml/badge.svg)](https://github.com/ditto1501-oss/mini-swe-agent/actions/workflows/test.yml)

用 Python 标准库从零实现的终端编程 Agent。模型提出行动，执行器负责读写、搜索与运行命令。你可以指定一条验收命令，让失败的测试结果驱动下一轮修复。

[实验设计](docs/EVALUATION.md) · [项目进度](PROGRESS.md) · [开发日志](docs/DEVLOG.md)

## 快速运行

Python 3.9+，只用标准库。在仓库根目录执行，Windows 可将 python3 换为 py。

```sh
python3 agent.py --demo
python3 benchmark.py
python3 -m unittest discover -s tests -v
```

演示在临时目录创建错误的加法函数和检查脚本。固定动作通过真实执行器运行，预期先看到 Test exit: 1，再看到 Test exit: 0 和 Repair verified.。无需联网或配置模型。

## 接入模型

配置兼容 Chat Completions 的服务。以下为 macOS 或 Linux 示例，端口与模型名按实际服务替换。需要鉴权时通过环境变量 SWE_API_KEY 注入。只连接可信服务，远程连接使用 HTTPS。

```sh
export SWE_BASE_URL=http://localhost:8000/v1
export SWE_MODEL=your-model
mkdir scratch
printf 'def add(a, b): return a - b\n' > scratch/calc.py
printf 'from calc import add\nassert add(2, 3) == 5\n' > scratch/check.py
python3 -B scratch/check.py
python3 agent.py --root scratch --task "Fix add in calc.py. Run python -B check.py before and after. Do not change check.py." --trace run.jsonl --verify python -B check.py
python3 -B scratch/check.py
```

首次检查应失败。最后独立核对检查脚本未变、实现正确且退出码为零。把 `--verify` 放在最后，其后全部参数组成验收命令。每次 finish 都需要确认验收，退出码非零会追加修复任务。省略该选项时输出仅为模型自报。`--trace` 只新建文件，重跑请换文件名。最多请求 20 轮，可用 `--max-steps` 调整。

**只在隔离的、无敏感数据的一次性环境中使用。** 文件内容与命令输出会发送给模型。读和搜自动执行，文件差异与命令逐次展示并要求输入 y。命令在本机以当前用户身份运行，可以访问工作区外资源。工作目录、路径检查和 20 秒超时均不提供沙箱隔离。拒绝可疑命令，按 Ctrl+C 中止。

## 阅读顺序

1. [agent.py](agent.py) 接收任务、连接模型并展示人工审批。
2. [mini_swe/core.py](mini_swe/core.py) 定义动作协议，校验 JSON，管理任务列表、历史、轮数和验收状态。
3. [mini_swe/tools.py](mini_swe/tools.py) 实现文件操作、差异预览、命令超时和输出截断。
4. [benchmark.py](benchmark.py) 在独立临时目录复现缺陷，比较离线回放和真实模型的修复结果。

```mermaid
flowchart LR
    A[Task] --> B[Model]
    B --> C{Parse}
    C -->|invalid| B
    C -->|tool| D[Execute]
    D -->|observation| B
    C -->|finish| E{Verify}
    E -->|failed| B
    E -->|passed| F[Verified]
    E -->|no check| G[Unverified]
```

配合 [ReAct](https://arxiv.org/abs/2210.03629) 学习行动和观察，配合 [SWE-agent](https://arxiv.org/abs/2405.15793) 分析工具接口。开发与验收见 [项目进度](PROGRESS.md)。

## 跨设备协作

Windows 和 macOS 上的 Codex 对话彼此独立。GitHub 仓库是共享代码、开发进度和已记录决策的唯一事实来源，不依赖 Codex 原生 Handoff 或聊天记录同步。

本地尚未提交、推送的内容不代表另一台设备已经收到。同步时需同时确认本地文件、提交记录和远程分支状态。

| 文件 | 用途 |
| --- | --- |
| [AGENTS.md](AGENTS.md) | 两端 Codex 共同遵守的开发与同步规则 |
| [PROGRESS.md](PROGRESS.md) | 当前阶段、已完成事项、待办、问题与下一步 |
| [docs/DEVLOG.md](docs/DEVLOG.md) | 按时间追加的讨论、决策、实验和交接记录 |

## 开始使用

在本机项目目录中先检查工作区与关联信息。以下 Git 命令适用于 macOS 终端、Windows PowerShell 和 Git Bash：

```text
git status --short --branch
git branch -vv
git remote -v
git log -5 --oneline
```

工作区干净、分支及上游正确、没有冲突时，再执行：

```text
git pull --ff-only
```

随后阅读 `AGENTS.md`、`README.md`、`PROGRESS.md` 和相关开发日志，再决定下一步。遇到未提交修改、分支分叉或记录不一致时，先告知用户并处理，不能覆盖已有成果。

切换设备后先运行离线测试。

## 结束或切换设备

更新进度与日志，检查变更及敏感信息，展示变更摘要并准备 commit message。只有获得用户明确授权后，才执行 `git commit` 与 `git push`。

远程同步完成后，另一端在工作区干净时执行 `git pull --ff-only`，并通过仓库文档恢复上下文。完整规则见 `AGENTS.md`。
