# 作业四 · 第一题：为 Pi 增加项目长期记忆

`login_demo/` 沿用课程 `course_code/week04/4-5/corpus/` 的 Python 会话代码和测试指南。课程语料没有实际的 `tests/test_session.py`，这里按指南补了到期边界和续期两个用例。项目记忆由固定版本的 `pi-okf-memory` 存成项目目录内的 Markdown、索引和日志。

## 快速验证

在本目录运行，环境需要 Pi、Node.js 以及装有 pytest 的 Python。

```bash
npm ci --ignore-scripts
python -m pip install pytest    # 已安装可跳过
python scripts/verify.py
```

验证器在临时副本中还原迁移前的测试路径，用三个独立的 Pi RPC 进程直接调用真实插件工具，依次验证写入和落盘、全新会话检索并核对文件、迁移测试并更新同一条记忆。最后创建一条临时记录并验证文件删除及该 ID 不再出现在查询结果中。这条验证路径不需要模型登录，交付目录保留验收后的项目和长期记忆。

[建库](evidence/01-write.png) · [跨会话查询与核对](evidence/02-recall.png) · [运行测试并更新](evidence/03-update.png)

三张图摘录了登录模型后，在三个独立 Pi 会话中的真实对话和工具回执。工具回执保留当时的临时运行路径。每张图下方标注合并后在作业目录中的文件位置。删除另由离线验证器检查。

## 查看验收后的项目

`login_demo/` 是唯一的交付项目，保留第三个会话结束后的状态，包括迁移后的测试、同步后的测试指南及实际生成的 OKF 记忆库。[会话测试入口](login_demo/.pi/okf-memory/fact/会话测试入口.md) · [记忆索引](login_demo/.pi/okf-memory/index.md) · [变更日志](login_demo/.pi/okf-memory/log.md)

- 直接查看或继续使用最终记忆，运行 `./run-pi.sh`。
- 从建库开始重跑，使用上面的离线验证器或下面的交互步骤。

## 交互式复现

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
