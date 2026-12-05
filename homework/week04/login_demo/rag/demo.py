"""Replay the two login_demo TTL versions on a disposable corpus copy."""

from argparse import ArgumentParser
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import re

from rag import ChineseEmbedding, QUESTION, ROOT, activate, build, print_build, print_query
from rag import read_sources, search, update


def save_output(path: Path, output: StringIO):
    text = output.getvalue()
    path.write_text(text, encoding="utf-8")
    print(text, end="")


def validate_answer(answer, minutes, other):
    text = answer["text"]
    if not re.search(rf"(?<!\d){minutes}\s*分钟", text) or re.search(rf"(?<!\d){other}\s*分钟", text):
        raise ValueError(f"预期回答 {minutes} 分钟，得到：{text}")
    if not any(
        re.search(rf"(?<!\d){minutes}\s*(?:分钟|\*\s*60)", entry["text"])
        for entry in answer["citations"].values()
    ):
        raise ValueError(f"引用未支撑 {minutes} 分钟")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="new output directory for the demo")
    parser.add_argument("--ollama-url", default=os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"))
    parser.add_argument("--model", default="qwen3:4b")
    args = parser.parse_args()
    work = args.work
    work.mkdir(parents=True, exist_ok=False)
    corpus, store = work / "corpus", work / "indexes"
    for path, text in read_sources(ROOT).items():
        file = corpus / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    embedding = ChineseEmbedding()
    output = StringIO()
    with redirect_stdout(output):
        baseline = build(read_sources(corpus), store, embedding)
        activate(store, baseline)
        print_build(store, baseline)
    save_output(work / "01-build.txt", output)

    manifest, rankings = search(corpus, store, embedding, QUESTION)
    output = StringIO()
    with redirect_stdout(output):
        answer = print_query(manifest, rankings, QUESTION, args.ollama_url, args.model, False)
        validate_answer(answer, 30, 20)
    save_output(work / "02-query.txt", output)

    output = StringIO()
    with redirect_stdout(output):
        print("资料副本：登录会话有效期 30 → 20 分钟；支付会话仍为 5 分钟。")
        removed = update(corpus, store, embedding, 20)
        manifest, rankings = search(corpus, store, embedding, QUESTION)
        if not removed or any(hit.node.node_id in removed for hits in rankings.values() for hit in hits):
            raise AssertionError("需要移除的旧分块未退出检索")
        print("旧节点回归检查：向量、BM25、RRF 均未命中旧分块。")
        answer = print_query(manifest, rankings, QUESTION, args.ollama_url, args.model, False)
        validate_answer(answer, 20, 30)
    save_output(work / "03-update.txt", output)


if __name__ == "__main__":
    main()
