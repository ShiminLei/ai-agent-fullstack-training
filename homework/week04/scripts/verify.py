"""Verify the course plugin in three real Pi processes, without a model login."""

import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
GUIDE = Path("docs/testing-guide.md")
OLD = "tests/test_session.py"
NEW = "tests/auth/test_session.py"
TITLE = "会话测试入口"


class Pi:
    def __init__(self, process):
        self.process = process

    async def tool(self, name, **params):
        request = {
            "type": "prompt",
            "id": "memory-tool",
            "message": "/memory-check " + json.dumps({"name": name, "params": params}),
        }
        self.process.stdin.write((json.dumps(request) + "\n").encode())
        await self.process.stdin.drain()

        result = None
        while line := await asyncio.wait_for(self.process.stdout.readline(), timeout=15):
            event = json.loads(line)
            if event.get("method") == "notify":
                if event.get("notifyType") == "error":
                    raise RuntimeError(event["message"])
                result = json.loads(event["message"])
            if event.get("id") == request["id"]:
                if not event["success"] or result is None:
                    raise RuntimeError(f"Pi did not return a tool result: {event}")
                return result["details"], result["content"][0]["text"]
        raise RuntimeError("Pi exited before returning a tool result")


@asynccontextmanager
async def pi_session(project, agent_dir):
    process = await asyncio.create_subprocess_exec(
        "pi", "--agent-dir", str(agent_dir), "--mode", "rpc", "--no-session",
        "--no-extensions", "-e", str(ROOT / "scripts/verify-extension.ts"),
        cwd=project,
        env={**os.environ, "OKF_MEMORY_ROOT": str(project / ".pi/okf-memory"),
             "PI_SKIP_VERSION_CHECK": "1"},
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        yield Pi(process)
    finally:
        process.stdin.close()
        await asyncio.wait_for(process.wait(), timeout=15)


def read_sources(project, test_path):
    guide = (project / GUIDE).read_text()
    command = re.search(r"`(python -m pytest [^`]+)`", guide).group(1)
    assert test_path in command
    source = (project / test_path).read_text()
    tests = ", ".join(re.findall(r"^def (test_\w+)\(", source, re.M))
    return command, (
        f"> login_demo 会话测试入口与验证范围。\n\n# 当前入口\n- 测试文件：`{test_path}`\n- 运行命令：`{command}`\n"
        f"# 来源\n- `{GUIDE}#测试入口`\n- `{test_path}`：{tests}\n"
    )


def print_evidence(label, messages):
    print(f"=== {label} ===")
    print("\n".join(messages))
    print()


async def verify(project, agent_dir):
    original_command, body = read_sources(project, OLD)
    async with pi_session(project, agent_dir) as pi:
        created, response = await pi.tool(
            "okf_remember", title=TITLE, type="Fact",
            content=body + "# 验证结果\n已核对测试文件和指南，本次尚未执行。\n",
        )
        assert created["status"] == "created", created
        record = Path(created["filePath"])
        assert record.is_file() and original_command in record.read_text()
        assert (record.parents[1] / "index.md").is_file()
        print_evidence("01 建库 · Pi 进程 A", [
            "$ okf_remember", response, f"实际落盘：{record}", body.rstrip(),
        ])

    async with pi_session(project, agent_dir) as pi:
        matches, response = await pi.tool("okf_search", query=TITLE)
        assert matches["count"] == 1 and created["conceptId"] in response, matches
        recalled, _ = await pi.tool("okf_read", concept_id=created["conceptId"])
        assert original_command in recalled["body"] and (project / OLD).is_file()
        print_evidence("02 查询对比 · Pi 进程 B（全新会话）", [
            "$ okf_search → okf_read", response.splitlines()[0],
            f"命中 ID：{recalled['conceptId']}",
            f"记忆中的入口：{original_command}",
            f"当前文件核对：{OLD} 存在",
            f"来源：{GUIDE}#测试入口",
            f"核对结论：当前入口为 {original_command}",
        ])

    (project / NEW).parent.mkdir(parents=True, exist_ok=True)
    (project / OLD).rename(project / NEW)
    guide = project / GUIDE
    guide.write_text(guide.read_text().replace(OLD, NEW))
    command, body = read_sources(project, NEW)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", NEW, "-q"],
        cwd=project, check=True, capture_output=True, text=True,
    )

    async with pi_session(project, agent_dir) as pi:
        updated, response = await pi.tool(
            "okf_remember", title=TITLE, type="Fact",
            content=body + f"# 验证结果\n实际执行：`{command}`\n\n{result.stdout}\n",
        )
        assert updated["status"] == "updated", updated
        assert updated["conceptId"] == created["conceptId"]
        assert Path(updated["filePath"]) == record
        recalled, _ = await pi.tool("okf_read", concept_id=created["conceptId"])
        assert command in recalled["body"] and original_command not in recalled["body"]
        assert not (project / OLD).exists()
        matches, _ = await pi.tool("okf_search", query=TITLE)
        assert matches["count"] == 1 and OLD not in matches["results"][0]["description"]
        print_evidence("03 更新 · Pi 进程 C", [
            "$ " + command, result.stdout.strip(), "$ okf_remember → okf_read",
            response, f"原记录 ID：{created['conceptId']}",
            f"更新后入口：{command}", f"当前文件核对：{NEW} 存在",
        ])

        temporary, _ = await pi.tool(
            "okf_remember", title="删除验证临时记录", type="Fact",
            content="# 用途\n用于验证删除。\n",
        )
        assert temporary["status"] == "created", temporary
        deleted, _ = await pi.tool(
            "okf_forget", concept_id=temporary["conceptId"], delete_file=True,
        )
        assert deleted["status"] == "forgotten", deleted
        assert not Path(temporary["filePath"]).exists()
        matches, _ = await pi.tool("okf_search", query="删除验证临时记录")
        assert all(hit["conceptId"] != temporary["conceptId"] for hit in matches["results"]), matches
        print("删除验证通过：临时记录已删除，文件不存在，搜索结果里没有该 ID。")


def prepare_project(project):
    shutil.copytree(ROOT / "login_demo", project, ignore=shutil.ignore_patterns(
        ".pi", ".venv", "__pycache__", ".pytest_cache",
    ))
    (project / NEW).rename(project / OLD)
    guide = project / GUIDE
    guide.write_text(guide.read_text().replace(NEW, OLD))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", type=Path, help="create a fresh pre-migration project for an interactive run")
    args = parser.parse_args()
    if args.prepare:
        project = args.prepare.resolve()
        prepare_project(project)
        print(project)
        sys.exit(0)

    with TemporaryDirectory(prefix="week04-memory-") as tmp:
        workspace = Path(tmp).resolve()
        project = workspace / "login_demo"
        prepare_project(project)
        asyncio.run(verify(project, workspace / "pi-agent"))
