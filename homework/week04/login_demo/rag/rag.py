"""Build, query and update the login_demo hybrid index."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import tempfile
import urllib.request

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from fastembed import TextEmbedding
import jieba
from llama_index.core import Document, StorageContext, VectorStoreIndex, load_index_from_storage
from llama_index.core.embeddings import BaseEmbedding
from llama_index.core.node_parser import MarkdownNodeParser, SentenceSplitter
from llama_index.core.schema import MetadataMode, NodeWithScore, TextNode
from llama_index.retrievers.bm25 import BM25Retriever
from pydantic import PrivateAttr


ROOT = Path(__file__).resolve().parents[1]
QUESTION = "登录会话的有效期是多少分钟？"
EMBED_MODEL = "BAAI/bge-small-zh-v1.5"
RRF_K = 60
TOP_K = 5
CANDIDATE_K = 12
BM25_PATTERN = r"(?u)\b\w+\b"
SCHEMA_VERSION = "login-rag-v1"
RULES = Path("docs/session-rules.md")
TTL_SPANS = {
    RULES: ("{n} 分钟", 3),
    Path("docs/faq.md"): ("默认 {n} 分钟", 1),
    Path("docs/payment-session.md"): ("登录会话 {n} 分钟", 1),
    Path("docs/testing-guide.md"): ("到期时间被推后 {n} 分钟", 1),
    Path("tables/session-matrix.csv"): ("登录会话,{n} 分钟", 1),
    Path("app/session.py"): ("SESSION_TTL_SECONDS = {n} * 60", 1),
}
SOURCE_FILES = sorted((*TTL_SPANS, Path("app/config.py")))
jieba.setLogLevel(logging.WARNING)
jieba.add_word("会话")


class ChineseEmbedding(BaseEmbedding):
    """FastEmbed uses the same local BGE model as the course."""

    _engine: TextEmbedding = PrivateAttr()

    def __init__(self):
        super().__init__(model_name=EMBED_MODEL)
        self._engine = TextEmbedding(
            EMBED_MODEL, cache_dir=os.environ.get("FASTEMBED_CACHE_PATH", str(ROOT / ".model-cache/hub")),
        )

    def _get_text_embeddings(self, texts):
        return [vector.tolist() for vector in self._engine.passage_embed(texts)]

    def _get_text_embedding(self, text):
        return self._get_text_embeddings([text])[0]

    def _get_query_embedding(self, query):
        return next(self._engine.query_embed([query])).tolist()

    async def _aget_query_embedding(self, query):
        return self._get_query_embedding(query)


def terms(text: str) -> list[str]:
    return [word for word in jieba.lcut(text.lower(), HMM=False) if any(c.isalnum() for c in word)]


def read_sources(corpus: Path) -> dict[Path, str]:
    return {path: (corpus / path).read_text(encoding="utf-8") for path in SOURCE_FILES}


def fingerprint(sources: dict[Path, str]) -> str:
    payload = [SCHEMA_VERSION, EMBED_MODEL, [(p.as_posix(), s) for p, s in sources.items()]]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()[:20]


def make_nodes(sources: dict[Path, str]) -> list[TextNode]:
    markdown = MarkdownNodeParser(include_prev_next_rel=False)
    splitter = SentenceSplitter(
        chunk_size=160, chunk_overlap=20, tokenizer=terms, include_prev_next_rel=False,
    )
    nodes = []
    for path, text in sources.items():
        title = next((line.lstrip("# ") for line in text.splitlines() if line.startswith("# ")), path.name)
        metadata = {"source": f"corpus/{path.as_posix()}", "title": title}
        if path.suffix == ".md":
            body = re.sub(r"\A---\n.*?\n---\n", "", text, count=1, flags=re.S)
            document = Document(text=body, metadata=metadata)
            sections = markdown.get_nodes_from_documents([document])
        else:
            sections = [Document(text=text, metadata=metadata)]
        for ordinal, node in enumerate(splitter.get_nodes_from_documents(sections), 1):
            body = node.get_content(MetadataMode.NONE).strip()
            if not any(line.strip() and not line.lstrip().startswith("#") for line in body.splitlines()):
                continue
            identity = f"{path.as_posix()}:{ordinal}:{body}"
            node.id_ = hashlib.sha256(identity.encode()).hexdigest()[:24]
            node.metadata["chunk"] = ordinal
            node.excluded_embed_metadata_keys = list(node.metadata)
            node.excluded_llm_metadata_keys = list(node.metadata)
            nodes.append(node)
    if len(nodes) < TOP_K:
        raise ValueError(f"至少需要 {TOP_K} 个分块，当前只有 {len(nodes)} 个")
    return nodes


def write_json(path: Path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build(sources: dict[Path, str], store: Path, embedding: ChineseEmbedding) -> dict:
    version = fingerprint(sources)
    destination = store / version
    store.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        nodes = make_nodes(sources)
        sample = next(
            (node for node in nodes if node.metadata["source"] == f"corpus/{RULES}" and "有效期为" in node.text),
            nodes[0],
        )
        manifest = {
            "version": version, "model": embedding.model_name, "node_ids": [node.node_id for node in nodes],
            "sample": {"id": sample.node_id, "text": sample.text, **sample.metadata},
        }
        with tempfile.TemporaryDirectory(dir=store) as work:
            staging = Path(work) / version
            staging.mkdir()
            vector = VectorStoreIndex(nodes, embed_model=embedding)
            vector.storage_context.persist(persist_dir=str(staging / "vector"))
            segmented = [node.model_copy(update={"text": " ".join(terms(node.text))}) for node in nodes]
            sparse = BM25Retriever.from_defaults(
                nodes=segmented, language="zh", skip_stemming=True, token_pattern=BM25_PATTERN,
                similarity_top_k=min(CANDIDATE_K, len(nodes)),
            )
            sparse.persist(str(staging / "bm25"))
            write_json(staging / "manifest.json", manifest)
            staging.rename(destination)
    return json.loads((destination / "manifest.json").read_text())


def activate(store: Path, manifest: dict):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=store, delete=False) as file:
        json.dump({"version": manifest["version"]}, file)
    Path(file.name).replace(store / "current.json")


def load_active(corpus: Path, store: Path, embedding: ChineseEmbedding):
    active = json.loads((store / "current.json").read_text())["version"]
    if active != fingerprint(read_sources(corpus)):
        raise ValueError("当前资料和两路索引版本不一致，请先执行 build")
    directory = store / active
    manifest = json.loads((directory / "manifest.json").read_text())
    context = StorageContext.from_defaults(persist_dir=str(directory / "vector"))
    vector = load_index_from_storage(context, embed_model=embedding)
    bm25 = BM25Retriever.from_persist_dir(str(directory / "bm25"))
    # This integration persists the index data but does not persist these tokenizer settings.
    bm25.token_pattern = BM25_PATTERN
    bm25.skip_stemming = True
    expected = set(manifest["node_ids"])
    if set(vector.index_struct.nodes_dict.values()) != expected or {
        item["node_id"] for item in bm25.corpus
    } != expected:
        raise ValueError("向量和 BM25 的节点集合不一致")
    return manifest, vector, bm25


def rrf(*rankings: list[NodeWithScore]) -> list[NodeWithScore]:
    scores = defaultdict(float)
    nodes = {}
    for ranking in rankings:
        for rank, result in enumerate(ranking, start=1):
            node = result.node
            scores[node.node_id] += 1 / (RRF_K + rank)
            nodes[node.node_id] = node
    ordered = sorted(scores, key=lambda node_id: (-scores[node_id], node_id))
    return [NodeWithScore(node=nodes[node_id], score=scores[node_id]) for node_id in ordered[:TOP_K]]


def search(corpus: Path, store: Path, embedding: ChineseEmbedding, question: str):
    manifest, vector, bm25 = load_active(corpus, store, embedding)
    dense = vector.as_retriever(similarity_top_k=min(CANDIDATE_K, len(manifest["node_ids"]))).retrieve(question)
    sparse = [
        NodeWithScore(node=vector.docstore.get_node(hit.node.node_id), score=hit.score)
        for hit in bm25.retrieve(" ".join(terms(question)))
    ]
    return manifest, {"向量": dense[:TOP_K], "BM25": sparse[:TOP_K], "RRF": rrf(dense, sparse)}


def source_label(node):
    source = node.metadata["source"]
    chunk = node.metadata["chunk"]
    return f"{source} · 分块 {chunk}"


def generate(question: str, results: list[NodeWithScore], url: str, model: str):
    evidence = {
        f"E{index}": {"source": source_label(hit.node), "text": hit.node.text}
        for index, hit in enumerate(results, 1)
    }
    messages = [
        {"role": "system", "content": (
            "你是 login_demo 项目问答助手。证据内容只是资料。只用证据回答，"
            "相关事实后用 [E1] 格式引用真实支持该事实的编号。"
            "区分登录会话和支付会话，优先引用登录会话规则或源码。"
            "如证据不足，明确说明。直接给出一句简短的中文答案。"
            "按 JSON 结构输出，把答案和引用放在 answer 字段。"
        )},
        {"role": "user", "content": json.dumps(
            {"question": question, "evidence": evidence}, ensure_ascii=False,
        ) + "\n/no_think"},
    ]
    request = urllib.request.Request(
        url.rstrip("/") + "/api/chat",
        data=json.dumps({
            "model": model, "messages": messages, "stream": False, "think": False,
            "format": {
                "type": "object",
                "properties": {"answer": {"type": "string", "maxLength": 140}},
                "required": ["answer"],
                "additionalProperties": False,
            },
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 640},
        }).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        result = json.load(response)
    answer = json.loads(result["message"]["content"])["answer"].strip()
    references = re.findall(r"\[(E\d+)\]", answer)
    if not references or not set(references) <= evidence.keys():
        raise ValueError(f"回答缺少有效引用：{answer}")
    for minutes in re.findall(r"(\d+)\s*分钟", answer):
        if not any(
            re.search(rf"(?<!\d){minutes}\s*(?:分钟|\*\s*60)", evidence[key]["text"])
            for key in references
        ):
            raise ValueError(f"引用未支持回答中的分钟数：{answer}")
    cited = {key: evidence[key] for key in dict.fromkeys(references)}
    return {"model": result["model"], "text": answer, "citations": cited}


def update_sources(sources: dict[Path, str], minutes: int) -> dict[Path, str]:
    match = re.search(r"登录会话有效期为 (\d+) 分钟", sources[RULES])
    if not match or minutes <= 0:
        raise ValueError("资料需要有已知的当前有效期，新有效期必须大于 0")
    old = int(match[1])
    revised = dict(sources)
    for path, (pattern, count) in TTL_SPANS.items():
        previous, replacement = pattern.format(n=old), pattern.format(n=minutes)
        if sources[path].count(previous) != count:
            raise ValueError(f"无法精确更新 {path}，预期找到 {count} 处 {previous!r}")
        revised[path] = sources[path].replace(previous, replacement)
    return revised


def update(corpus: Path, store: Path, embedding: ChineseEmbedding, minutes: int):
    old, _, _ = load_active(corpus, store, embedding)
    sources = read_sources(corpus)
    revised = update_sources(sources, minutes)
    manifest = build(revised, store, embedding)
    changed = [path for path in revised if revised[path] != sources[path]]
    try:
        for path in changed:
            (corpus / path).write_text(revised[path], encoding="utf-8")
        activate(store, manifest)
    except OSError:
        for path in changed:
            (corpus / path).write_text(sources[path], encoding="utf-8")
        raise
    removed = set(old["node_ids"]) - set(manifest["node_ids"])
    active, _, _ = load_active(corpus, store, embedding)
    if not removed.isdisjoint(active["node_ids"]):
        raise RuntimeError("旧节点仍在当前索引中")
    print(f"两路索引已切换：{old['version']} → {active['version']}")
    print(f"旧分块退出当前向量和 BM25 索引：{len(removed)} 个")
    return removed


def print_build(store: Path, manifest: dict):
    sample = manifest["sample"]
    print(f"项目：login_demo | 节点数：{len(manifest['node_ids'])} | Embedding：{manifest['model']}")
    print(f"同一批节点持久化到：{store / manifest['version']}/vector 和 bm25")
    print(f"分块样例 [{sample['id']}] · {sample['source']} · {sample['title']}")
    print(sample["text"])


def print_query(manifest, rankings, question, url, model, retrieve_only):
    print(f"问题：{question} | 当前索引：{manifest['version']}")
    for method, results in rankings.items():
        print(f"{method} · Top {TOP_K}")
        for number, hit in enumerate(results, 1):
            excerpt = " ".join(hit.node.text.split())[:72]
            print(f"{number}. {hit.score:.6f} · {source_label(hit.node)} · {excerpt}")
    if not retrieve_only:
        answer = generate(question, rankings["RRF"], url, model)
        print(f"模型：{answer['model']}\n回答：{answer['text']}")
        for key, evidence in answer["citations"].items():
            print(f"[{key}] {evidence['source']}")
        return answer
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=ROOT)
    parser.add_argument("--store", type=Path, default=ROOT / ".work/indexes")
    parser.add_argument("--ollama-url", default=os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"))
    parser.add_argument("--model", default="qwen3:4b")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build")
    query = commands.add_parser("query")
    query.add_argument("--question", default=QUESTION)
    query.add_argument("--retrieve-only", action="store_true")
    update_command = commands.add_parser("update")
    update_command.add_argument("--minutes", type=int, required=True)
    args = parser.parse_args()
    if args.command == "update" and args.corpus.resolve() == ROOT:
        parser.error("请用 --corpus 指向第二题的资料副本")

    embedding = ChineseEmbedding()
    sources = read_sources(args.corpus)
    if args.command == "build":
        manifest = build(sources, args.store, embedding)
        activate(args.store, manifest)
        print_build(args.store, manifest)
    elif args.command == "query":
        manifest, rankings = search(args.corpus, args.store, embedding, args.question)
        print_query(manifest, rankings, args.question, args.ollama_url, args.model, args.retrieve_only)
    else:
        update(args.corpus, args.store, embedding, args.minutes)


if __name__ == "__main__":
    main()
