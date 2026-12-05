# 作业四 · login_demo

两题共用 `login_demo/`。第一题记录并复用会话测试入口，第二题基于登录资料检索并回答会话有效期。

| 题目 | 可运行入口 | 验收图 |
| --- | --- | --- |
| 第一题 · Pi 项目长期记忆 | [启动 Pi](run-pi.sh) · [验证脚本](scripts/verify.py) | [建库](evidence/01-write.png) · [跨会话查询](evidence/02-recall.png) · [更新](evidence/03-update.png) |
| 第二题 · LlamaIndex 混合检索 | [复现脚本](login_demo/rag/demo.py) · [检索实现](login_demo/rag/rag.py) | [建库](evidence/rag/01-build.png) · [三路查询与回答](evidence/rag/02-query.png) · [更新后的回答](evidence/rag/03-update.png) |

## 第一题：为 Pi 增加项目长期记忆

`login_demo/` 沿用课程 `course_code/week04/4-5/corpus/` 的 Python 会话代码和测试指南。课程语料没有实际的 `tests/test_session.py`，这里按指南补了到期边界和续期两个用例。项目记忆由固定版本的 `pi-okf-memory` 存成项目目录内的 Markdown、索引和日志。

### 快速验证

在本目录运行，环境需要 Pi、Node.js 以及装有 pytest 的 Python。

```bash
npm ci --ignore-scripts
python -m pip install pytest    # 已安装可跳过
python scripts/verify.py
```

验证器在临时副本中还原迁移前的测试路径，用三个独立的 Pi RPC 进程直接调用真实插件工具，依次验证写入和落盘、全新会话检索并核对文件、迁移测试并更新同一条记忆。最后创建一条临时记录并验证文件删除及该 ID 不再出现在查询结果中。这条验证路径不需要模型登录，交付目录保留验收后的项目和长期记忆。

三张图摘录了登录模型后，在三个独立 Pi 会话中的真实对话和工具回执。工具回执保留当时的临时运行路径。每张图下方标注合并后在作业目录中的文件位置。删除另由离线验证器检查。

### 查看验收后的项目

`login_demo/` 是唯一的交付项目，保留第三个会话结束后的状态，包括迁移后的测试、同步后的测试指南及实际生成的 OKF 记忆库。[会话测试入口](login_demo/.pi/okf-memory/fact/会话测试入口.md) · [记忆索引](login_demo/.pi/okf-memory/index.md) · [变更日志](login_demo/.pi/okf-memory/log.md)

- 直接查看或继续使用最终记忆，运行 `./run-pi.sh`。
- 从建库开始重跑，使用上面的离线验证器或下面的交互步骤。

### 交互式复现

从本目录运行以下命令，在临时副本里从建库前开始。首次使用时在 Pi 里用 `/login` 配置模型。启动脚本将 `OKF_MEMORY_ROOT` 固定为当前项目的 `.pi/okf-memory`。

```bash
demo_parent="$(mktemp -d)"
python scripts/verify.py --prepare "$demo_parent/login_demo"
./run-pi.sh "$demo_parent/login_demo"
```

1. **建库**。让 Pi 实际读取 `tests/test_session.py` 和 `docs/testing-guide.md`，用 `okf_remember` 保存标题为「会话测试入口」的 Fact。正文以 `> login_demo 会话测试入口与验证范围。` 作为稳定摘要，下面分别写 `# 当前入口`、`# 来源`、`# 验证结果`。请 Pi 报告插件返回的 `filePath`。未执行测试时注明「本次尚未执行」。
2. **新会话查询**。退出，重新运行相同的启动命令。让 Pi 用 `okf_search` 找到「会话测试入口」，再用 `okf_read` 读取命中的 ID，核对记录里的文件是否存在，并回答命令和来源。
3. **迁移和更新**。让 Pi 把测试移到 `tests/auth/test_session.py`，同步指南，执行 `python -m pytest tests/auth/test_session.py -q`。以原来的标题和 Fact 类型调用 `okf_remember`，保留原章节结构，把当前入口、来源、实际测试结果一起更新。再次用 `okf_read` 确认 ID 不变，当前入口已替换。
4. **删除**。新建一条只用于验证删除的记录，使用其 ID 调用 `okf_forget` 并传 `delete_file: true`，核对对应文件和搜索结果。

迁移后应通过的两个用例覆盖会话到期时刻和续期。课程原始指南还提到了退出登录，课程代码里的 `logout()` 仍是 TODO，当前用例没有执行这个场景。

## 第二题：LlamaIndex 向量与关键词混合检索 RAG

第二题直接读取同一个 `login_demo/` 的会话源码、测试指南、会话规则、FAQ 和会话对比资料。本次验收从这些文件生成 `login_demo/.work/rag-acceptance/corpus/`，在这份资料副本中将登录会话有效期从 30 分钟更新为 20 分钟。支付会话仍为 5 分钟。共用项目的源码和第一题测试保留 30 分钟基线。

### 运行

在 `homework/week04/login_demo/` 目录执行：

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r rag/requirements.txt
ollama pull qwen3:4b
.venv/bin/python rag/demo.py ".work/rag-acceptance-$(date +%s)"
```

运行前启动本机 Ollama。默认访问 `http://127.0.0.1:11434`，自定义端口可设置 `OLLAMA_URL`。首次建库下载公开的 `BAAI/bge-small-zh-v1.5` 权重，随后在本机计算 Embedding。回答由本机 Ollama 的 Qwen 模型生成。

验证脚本依次打印并保存建库、查询、更新三段输出。向量检索与 BM25 使用同一批节点 ID。BM25 在建库和查询时都用 jieba 分词，结果返回原始分块。两路各取最多 12 条候选，用 RRF 按排名融合，三路各展示前 5 条。生成阶段只把 RRF 前 5 条和来源编号交给模型，并检查返回的引用能否支撑回答中的分钟数。

向量和 BM25 各自持久化。资料更新后，先完成新版本的两路索引，再切换当前版本。加载时校验两路的节点 ID 集合一致，验证时同时检查旧分块从两路索引以及三路结果中退出。历次资料副本、索引和完整输出保存在 `login_demo/.work/` 下，可由代码重建。
