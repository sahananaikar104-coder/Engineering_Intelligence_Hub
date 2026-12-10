"""Reproducible measurements for the EIH paper.
Usage: python EIH_evaluate.py <backend_dir> <eih_repo> <requests_repo> [flask_repo]
Set EMBEDDING_PROVIDER=sentence-transformers to use the neural model (stops if it cannot be loaded).
Optional: set EIH_NEW_QUESTIONS=<file1.json>,<file2.json> (each a list of [question, gold_files, docs_file]) to also score extra EIH question sets; results go to retrieval_new, retrieval_new2, ...
Clean the repositories first: git clean -fdxq"""
import os, sys, time, json, math, re, collections, statistics as st, asyncio, logging
sys.path.insert(0, sys.argv[1])
from pathlib import Path
logging.disable(logging.CRITICAL)
from app.repository.file_scanner import FileScanner
from app.code_intelligence.ast_parser import PythonASTParser
from app.code_intelligence.generic_parser import GenericCodeParser
from app.rag.chunker import CodeAwareChunker
from app.rag.vector_store import VectorStore
from app.rag.retriever import RepositoryRetriever
from app.core.config import settings

fs, py, gen, ck = FileScanner(), PythonASTParser(), GenericCodeParser(), CodeAwareChunker()
OTHER = ["JavaScript","TypeScript","JavaScript (React)","TypeScript (React)","Go","Rust"]

def ingest(root, rid, vs):
    t0 = time.perf_counter()
    files = fs.scan_repository(Path(root))[0]
    chunks, n_ent, lines, nf = [], 0, 0, 0
    for f in files:
        c = f.get("content")
        if not c: continue
        nf += 1; lines += len(c.splitlines()); lang = f["language"]; ents = []
        if lang == "Python": ents = py.parse_source(c, f["path"]).get("entities", [])
        elif lang in OTHER: ents = gen.parse_source(c, f["path"], lang).get("entities", [])
        n_ent += len(ents)
        chunks += ck.chunk_file(f["path"], c, language=lang, entities=ents)
    t1 = time.perf_counter()
    vs.index_chunks(rid, chunks)
    t2 = time.perf_counter()
    return files, chunks, dict(files=nf, lines=lines, entities=n_ent, chunks=len(chunks),
                               parse_s=round(t1-t0,2), index_s=round(t2-t1,2))

QUERIES = [
 ("How is a GitHub repository cloned?", "repository/git_service.py"),
 ("Which code skips binary files and ignored folders while scanning?", "repository/file_scanner.py"),
 ("Where are Python classes and functions extracted from the syntax tree?", "code_intelligence/ast_parser.py"),
 ("How are JavaScript and TypeScript symbols parsed?", "code_intelligence/generic_parser.py"),
 ("How is the web framework of a project detected?", "code_intelligence/framework_detector.py"),
 ("Where is the function call graph constructed?", "code_intelligence/call_graph_engine.py"),
 ("How are source files split into pieces with line numbers?", "rag/chunker.py"),
 ("How are embedding vectors generated for text?", "rag/embeddings.py"),
 ("Where are vectors stored and searched by similarity?", "rag/vector_store.py"),
 ("How are retrieved results re-ranked before answering?", "rag/retriever.py"),
 ("How are file and line citations attached to an answer?", "rag/citation_builder.py"),
 ("How is task complexity classified and the agents executed in order?", "agents/orchestrator.py"),
 ("Which fields are shared between agents during a task?", "agents/state.py"),
 ("How are proposed code changes checked for syntax errors and failing tests?", "agents/validation_agent.py|agents/tools.py"),
 ("How are quality and security scores assigned to generated code?", "agents/review_agent.py"),
 ("Which agent writes the implementation code for a requirement?", "agents/code_agent.py"),
 ("How are unit tests generated for new code?", "agents/test_agent.py"),
 ("How is a user requirement broken down into a plan?", "agents/requirement_agent.py"),
 ("Where are Mermaid diagrams produced during a task?", "agents/diagram_agent.py"),
 ("How is a temporary workspace created and a diff produced?", "repository/workspace_manager.py"),
 ("How are secrets and tokens hidden from terminal output?", "sandbox/secret_redactor.py"),
 ("How are commands executed with a timeout in the sandbox?", "sandbox/sandbox_runner.py"),
 ("How does the system decide which test command a project uses?", "sandbox/project_detector.py"),
 ("How is the database engine and session initialised?", "database/connection.py"),
 ("Which language model provider is selected at runtime?", "llm/provider.py"),
 ("How are environment settings such as retry limits configured?", "core/config.py"),
 ("How are unsafe file paths and repository URLs rejected?", "core/security.py"),
 ("Which API endpoint approves or rejects staged changes?", "api/v1/changes.py|api/v1/tasks.py"),
 ("How are changes committed and pushed to GitHub?", "api/v1/github_publish.py"),
 ("How is documentation generated and checked for gaps?", "services/documentation_service.py|api/v1/documentation.py"),
]

# Second question set (Requests), written before the hybrid retriever was run on it
REQ_QUERIES = [(q, "requests/" + g) for q, g in [
 ("How are redirects followed and limited?", "sessions.py"),
 ("How is basic and digest authentication applied to a request?", "auth.py"),
 ("Where are connection pools and SSL certificate verification handled?", "adapters.py"),
 ("Which errors are raised for timeouts and failed connections?", "exceptions.py"),
 ("How are cookies stored and merged between requests?", "cookies.py"),
 ("How is a response body decoded to text or JSON?", "models.py"),
 ("How are proxy settings read from environment variables?", "utils.py|sessions.py"),
 ("Which functions provide the simple get and post interface?", "api.py"),
 ("How are numeric HTTP codes given readable names?", "status_codes.py"),
 ("How can a callback run after a response is received?", "hooks.py|sessions.py"),
 ("How is a case-insensitive header dictionary implemented?", "structures.py"),
 ("Where is the location of the CA bundle provided?", "certs.py"),
 ("How is debugging information about installed versions printed?", "help.py"),
 ("How are multipart file uploads encoded?", "models.py"),
 ("How are request settings merged with session defaults?", "sessions.py"),
 ("How are streamed downloads iterated in chunks?", "models.py"),
 ("How is the character encoding guessed from headers?", "utils.py"),
 ("What are the package version and author details?", "__version__.py"),
 ("How is a prepared request sent over the transport?", "adapters.py|sessions.py"),
 ("How are header values validated before sending?", "utils.py"),
]]

def hit(path, gold):
    p = "/" + path.replace("\\", "/")
    return any(p.endswith("/" + g) for g in gold.split("|"))

def score(rank_fn, queries=QUERIES):
    ranks = []
    for q, gold in queries:
        res = rank_fn(q)[:5]
        ranks.append(next((i+1 for i, r in enumerate(res) if hit(r["file_path"], gold)), 0))
    n = len(ranks)
    return {"hit@1": sum(r == 1 for r in ranks)/n, "hit@3": sum(0 < r <= 3 for r in ranks)/n,
            "hit@5": sum(r > 0 for r in ranks)/n, "mrr@5": sum(1/r for r in ranks if r)/n, "ranks": ranks}

def tok(s): return re.findall(r"[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", s).lower())

def bm25(chunks, k1=1.5, b=0.75):
    docs = [collections.Counter(tok(c["content"])) for c in chunks]
    L = [sum(d.values()) for d in docs]; avg = st.mean(L); df = collections.Counter(w for d in docs for w in d)
    N = len(docs)
    def rank(q):
        s = []
        for i, d in enumerate(docs):
            v = sum(math.log(1+(N-df[w]+.5)/(df[w]+.5)) * d[w]*(k1+1)/(d[w]+k1*(1-b+b*L[i]/avg)) for w in set(tok(q)) if w in d)
            s.append((v, i))
        return [chunks[i] for _, i in sorted(s, reverse=True)[:5]]
    return rank


def wilson(k, n, z=1.96):
    p = k/n; d = 1+z*z/n; c = (p+z*z/(2*n))/d
    h = z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))/d
    return [round(c-h,3), round(c+h,3)]

def sign_test(a, b):
    """Exact two-sided sign test on per-question Hit@5 between rank lists a and b."""
    a_only = sum(1 for x, y in zip(a, b) if x > 0 and y == 0)
    b_only = sum(1 for x, y in zip(a, b) if x == 0 and y > 0)
    n = a_only + b_only
    p = 1.0 if n == 0 else min(1.0, 2*sum(math.comb(n, i) for i in range(min(a_only, b_only)+1))/2**n)
    return {"a_only": a_only, "b_only": b_only, "p": round(p, 3)}

def check_lines(rr, rid, files, queries):
    content = {f["path"]: f["content"].splitlines() for f in files if f.get("content")}
    ok = tot = 0; lat = []
    for q, _ in queries:
        t = time.perf_counter(); res = rr.retrieve_context(rid, q, top_k=5); lat.append((time.perf_counter()-t)*1000)
        for r in res:
            tot += 1; ok += r["content"] == "\n".join(content[r["file_path"]][r["start_line"]-1:r["end_line"]])
    return {"exact": ok, "total": tot}, {"median": round(st.median(lat), 1), "max": round(max(lat), 1)}

def evaluate(vs, rid, chunks, files, queries):
    rr = RepositoryRetriever(vs)
    methods = {"bm25": bm25(chunks),
               "hash_vector": lambda q: vs.query(rid, q, top_k=5),
               "retriever": lambda q: rr.retrieve_context(rid, q, top_k=5)}
    res = {k: score(f, queries) for k, f in methods.items()}
    n = len(queries)
    for k in res: res[k]["hit@5_ci95"] = wilson(round(res[k]["hit@5"]*n), n)
    res["sign_test_hit5_bm25_vs_retriever"] = sign_test(res["bm25"]["ranks"], res["retriever"]["ranks"])
    res["per_question"] = [{"question": q, "gold": g,
        "retriever_top5": [r["file_path"] for r in rr.retrieve_context(rid, q, top_k=5)],
        "bm25_top5": [r["file_path"] for r in methods["bm25"](q)]} for q, g in queries]
    lr, ms = check_lines(rr, rid, files, queries)
    return res, lr, ms

if __name__ == "__main__":
    vs = VectorStore(); out = {"ingestion": {}}
    svc = vs.embedding_service
    out["embedding"] = {"provider": svc.provider, "model": None}
    if svc.provider == "sentence-transformers":
        try:
            from sentence_transformers import SentenceTransformer
            SentenceTransformer(settings.EMBEDDING_MODEL)
        except Exception as e:
            sys.exit("STOP: sentence-transformers could not be loaded, so the project would silently use hashed vectors instead.\nReason: %r" % (e,))
        out["embedding"]["model"] = settings.EMBEDDING_MODEL
    for i, root in enumerate(sys.argv[2:]):
        files, chunks, stats = ingest(root, f"corpus{i}", vs)
        out["ingestion"][Path(root).name] = stats
        if i == 0:
            out["retrieval"], out["line_ranges"], out["retrieval_ms"] = evaluate(vs, f"corpus{i}", chunks, files, QUERIES)
            for j, qfile in enumerate([f for f in os.environ.get("EIH_NEW_QUESTIONS", "").split(",") if f.strip()]):
                # optional extra EIH question sets: JSON list of [question, gold_files, docs_file_or_empty]
                NQ = json.load(open(qfile.strip()))
                key = "new" if j == 0 else "new%d" % (j + 1)
                r_, lr_, ms_ = evaluate(vs, f"corpus{i}", chunks, files, [(q, g) for q, g, d in NQ])
                out["retrieval_" + key], out["line_ranges_" + key], out["retrieval_ms_" + key] = r_, lr_, ms_
        if i == 1:
            out["retrieval_requests"], out["line_ranges_requests"], out["retrieval_ms_requests"] = evaluate(vs, f"corpus{i}", chunks, files, REQ_QUERIES)
    print(json.dumps(out, indent=1))
