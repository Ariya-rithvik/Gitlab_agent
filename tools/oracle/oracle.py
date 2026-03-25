"""
AgentCore — Repo Oracle
Full semantic index of the GitLab repository.
Indexing: tree-sitter AST parser (runs as Cloud Run job on push)
Search:   Vertex AI text-embedding-004 + Firestore vector search
"""

import os
import json
import hashlib
import datetime
from typing import Optional
from google.cloud import firestore
from google.auth import default as gcp_default
import vertexai
from vertexai.language_models import TextEmbeddingModel
import gitlab

PROJECT_ID      = os.environ["GCP_PROJECT_ID"]
DB_NAME         = os.environ.get("FIRESTORE_DATABASE", "agentcore")
VERTEX_LOCATION = os.environ.get("VERTEX_LOCATION", "us-central1")
GL_URL          = os.environ.get("GITLAB_URL", "https://gitlab.com")
GL_TOKEN        = os.environ["GITLAB_TOKEN"]

SUPPORTED_EXTENSIONS = {
    ".py":  "python",
    ".ts":  "typescript",
    ".tsx": "typescript",
    ".js":  "javascript",
    ".jsx": "javascript",
    ".go":  "go",
    ".rb":  "ruby",
}

EMBEDDING_MODEL = "text-embedding-004"
SIMILARITY_THRESHOLD = 0.75


def _db() -> firestore.Client:
    creds, _ = gcp_default()
    return firestore.Client(project=PROJECT_ID, database=DB_NAME, credentials=creds)

def _gl() -> gitlab.Gitlab:
    return gitlab.Gitlab(GL_URL, private_token=GL_TOKEN)

def _embed_client():
    vertexai.init(project=PROJECT_ID, location=VERTEX_LOCATION)
    return TextEmbeddingModel.from_pretrained(EMBEDDING_MODEL)


# ── INDEXING (runs as Cloud Run job, triggered by GitLab push webhook) ─────────

def index_repository(project_id: int, ref: str = "HEAD", incremental: bool = True) -> dict:
    """
    Index an entire GitLab repository.
    If incremental=True, only re-index changed files since last run.
    Returns indexing stats.
    """
    db = _db()
    gl = _gl()
    project = gl.projects.get(project_id)
    embed   = _embed_client()

    if incremental:
        files_to_index = _get_changed_files(project, project_id, ref, db)
    else:
        files_to_index = _get_all_code_files(project, ref)

    stats = {"indexed": 0, "skipped": 0, "errors": 0, "total_functions": 0}

    for file_path in files_to_index:
        ext = "." + file_path.rsplit(".", 1)[-1] if "." in file_path else ""
        if ext not in SUPPORTED_EXTENSIONS:
            stats["skipped"] += 1
            continue
        try:
            f = project.files.get(file_path=file_path, ref=ref)
            content = f.decode().decode("utf-8", errors="replace")
            content_hash = hashlib.sha256(content.encode()).hexdigest()

            # Check if content changed (skip if hash matches)
            existing = db.collection("oracle_index").document(
                _doc_id(project_id, file_path)
            ).get()
            if existing.exists and existing.to_dict().get("content_hash") == content_hash:
                stats["skipped"] += 1
                continue

            # Parse AST
            parsed = _parse_file(content, SUPPORTED_EXTENSIONS[ext], file_path)

            # Generate embeddings for each function/class and for the whole file
            file_embedding = _get_embedding(embed, f"File: {file_path}\n{content[:2000]}")

            entry = {
                "project_id":     project_id,
                "file_path":      file_path,
                "language":       SUPPORTED_EXTENSIONS[ext],
                "content_hash":   content_hash,
                "content":        content,
                "functions":      parsed["functions"],
                "classes":        parsed["classes"],
                "imports":        parsed["imports"],
                "exports":        parsed["exports"],
                "line_count":     len(content.splitlines()),
                "file_embedding": file_embedding,
                "indexed_at":     _now(),
                "ref":            ref,
            }
            db.collection("oracle_index").document(
                _doc_id(project_id, file_path)
            ).set(entry)

            # Index each function separately for fine-grained search
            for fn in parsed["functions"]:
                fn_embedding = _get_embedding(
                    embed,
                    f"Function: {fn['name']}\nFile: {file_path}\n{fn.get('docstring','')}\n{fn.get('signature','')}"
                )
                db.collection("oracle_functions").document(
                    _doc_id(project_id, f"{file_path}::{fn['name']}")
                ).set({
                    **fn,
                    "project_id": project_id,
                    "file_path":  file_path,
                    "language":   SUPPORTED_EXTENSIONS[ext],
                    "embedding":  fn_embedding,
                    "indexed_at": _now(),
                })
                stats["total_functions"] += 1

            stats["indexed"] += 1
        except Exception as e:
            stats["errors"] += 1
            print(f"[Oracle] Error indexing {file_path}: {e}")

    # Update index metadata
    db.collection("oracle_meta").document(str(project_id)).set({
        "project_id":     project_id,
        "last_indexed":   _now(),
        "last_ref":       ref,
        "files_indexed":  stats["indexed"],
        "total_functions": stats["total_functions"],
    }, merge=True)

    print(f"[Oracle] Indexed: {stats}")
    return stats


def _parse_file(content: str, language: str, file_path: str) -> dict:
    """
    Parse a source file using tree-sitter to extract functions, classes, imports.
    Falls back to regex-based extraction if tree-sitter fails.
    """
    try:
        import tree_sitter_languages as tsl
        parser = tsl.get_parser(language)
        tree   = parser.parse(bytes(content, "utf-8"))
        return _extract_from_tree(tree, content, language)
    except Exception:
        return _regex_fallback_parse(content, language)


def _extract_from_tree(tree, content: str, language: str) -> dict:
    """Walk the AST and extract structural information."""
    functions = []
    classes   = []
    imports   = []
    exports   = []
    lines     = content.splitlines()

    def node_text(node):
        return content[node.start_byte:node.end_byte]

    def walk(node):
        if node.type in ("function_definition", "function_declaration", "method_definition", "arrow_function"):
            name_node = node.child_by_field_name("name")
            params_node = node.child_by_field_name("parameters")
            fn = {
                "name":      node_text(name_node) if name_node else "<anonymous>",
                "signature": node_text(node)[:120],
                "start_line": node.start_point[0] + 1,
                "end_line":   node.end_point[0] + 1,
                "params":    node_text(params_node) if params_node else "",
                "docstring": "",
            }
            # Try to get docstring (first string literal child)
            for child in node.children:
                if child.type in ("expression_statement", "string") and child.start_point[0] == node.start_point[0] + 1:
                    fn["docstring"] = node_text(child).strip('"\' ')[:200]
                    break
            functions.append(fn)

        elif node.type in ("class_definition", "class_declaration"):
            name_node = node.child_by_field_name("name")
            classes.append({
                "name":       node_text(name_node) if name_node else "<anon>",
                "start_line": node.start_point[0] + 1,
                "end_line":   node.end_point[0] + 1,
            })

        elif node.type in ("import_statement", "import_from_statement", "import_declaration"):
            imports.append(node_text(node)[:200])

        for child in node.children:
            walk(child)

    walk(tree.root_node)
    return {"functions": functions, "classes": classes, "imports": imports, "exports": exports}


def _regex_fallback_parse(content: str, language: str) -> dict:
    """Fallback parser using regex — less accurate but zero dependencies."""
    import re
    functions = []
    imports   = []

    if language == "python":
        for m in re.finditer(r'^def (\w+)\(([^)]*)\)', content, re.MULTILINE):
            functions.append({"name": m.group(1), "signature": m.group(0), "start_line": content[:m.start()].count('\n') + 1, "end_line": 0, "params": m.group(2), "docstring": ""})
        for m in re.finditer(r'^(?:import|from) .+', content, re.MULTILINE):
            imports.append(m.group(0))
    elif language in ("typescript", "javascript"):
        for m in re.finditer(r'(?:function|async function|const \w+ = (?:async )?(?:\([^)]*\)|[^=]+) =>)\s+(\w+)', content):
            functions.append({"name": m.group(1) if m.lastindex else "anonymous", "signature": m.group(0)[:120], "start_line": content[:m.start()].count('\n') + 1, "end_line": 0, "params": "", "docstring": ""})
        for m in re.finditer(r'^import .+', content, re.MULTILINE):
            imports.append(m.group(0))
    return {"functions": functions, "classes": [], "imports": imports, "exports": []}


def _get_embedding(embed_client, text: str) -> list[float]:
    """Get Vertex AI text embedding for a string."""
    try:
        result = embed_client.get_embeddings([text])
        return result[0].values
    except Exception as e:
        print(f"[Oracle] Embedding failed: {e}")
        return []


# ── SEARCH ────────────────────────────────────────────────────────────────────

def oracle_search(project_id: int, query: str, top_k: int = 5) -> list[dict]:
    """
    Semantic search across the full indexed codebase.
    Returns top_k most relevant functions/files with similarity scores.
    """
    db    = _db()
    embed = _embed_client()

    query_embedding = _get_embedding(embed, query)
    if not query_embedding:
        return []

    # Firestore vector search (requires Firestore vector index)
    # Falls back to in-memory cosine similarity if vector search not available
    try:
        results = (
            db.collection("oracle_functions")
              .where("project_id", "==", project_id)
              .find_nearest(
                  vector_field="embedding",
                  query_vector=query_embedding,
                  distance_measure=firestore.DistanceMeasure.COSINE,
                  limit=top_k,
              )
              .stream()
        )
        return [
            {**r.to_dict(), "similarity": 1 - r.distance}
            for r in results
            if (1 - r.distance) >= SIMILARITY_THRESHOLD
        ]
    except Exception:
        # Fallback: load all and compute cosine similarity in Python
        return _cosine_search_fallback(db, project_id, query_embedding, top_k)


def _cosine_search_fallback(db, project_id: int, query_vec: list, top_k: int) -> list[dict]:
    import math
    all_docs = db.collection("oracle_functions").where("project_id", "==", project_id).stream()
    scored = []
    for doc in all_docs:
        d = doc.to_dict()
        emb = d.get("embedding", [])
        if emb:
            sim = _cosine_sim(query_vec, emb)
            if sim >= SIMILARITY_THRESHOLD:
                scored.append({**d, "similarity": sim})
    scored.sort(key=lambda x: x["similarity"], reverse=True)
    return scored[:top_k]


def _cosine_sim(a: list, b: list) -> float:
    import math
    dot = sum(x * y for x, y in zip(a, b))
    mag_a = math.sqrt(sum(x * x for x in a))
    mag_b = math.sqrt(sum(x * x for x in b))
    return dot / (mag_a * mag_b) if mag_a and mag_b else 0.0


def oracle_get_file(project_id: int, file_path: str) -> dict:
    """Get full indexed content of a file."""
    db = _db()
    doc = db.collection("oracle_index").document(_doc_id(project_id, file_path)).get()
    return doc.to_dict() if doc.exists else {"error": f"File not indexed: {file_path}"}


def oracle_find_callers(project_id: int, function_name: str, file_path: str) -> list[dict]:
    """Find all files that import or call a specific function."""
    db = _db()
    results = []
    all_files = db.collection("oracle_index").where("project_id", "==", project_id).stream()
    for f in all_files:
        d = f.to_dict()
        content = d.get("content", "")
        if function_name in content and d.get("file_path") != file_path:
            results.append({
                "file_path": d["file_path"],
                "language":  d.get("language"),
                "mentions":  content.count(function_name),
            })
    return sorted(results, key=lambda x: x["mentions"], reverse=True)


def oracle_find_pattern(project_id: int, pattern_description: str) -> list[dict]:
    """Find existing code that implements a described pattern."""
    return oracle_search(project_id, f"pattern: {pattern_description}", top_k=3)


def oracle_get_changed_files(project_id: int, session_id: str) -> list[str]:
    """Get list of files modified in the current agent session."""
    db = _db()
    checkpoints = (
        db.collection("sessions").document(session_id)
          .collection("checkpoints").stream()
    )
    files = set()
    for cp in checkpoints:
        d = cp.to_dict()
        files.update(d.get("files", []))
    return list(files)


def oracle_get_stats(project_id: int) -> dict:
    """Return indexing stats for a project."""
    db  = _db()
    meta = db.collection("oracle_meta").document(str(project_id)).get()
    if not meta.exists:
        return {"indexed": False}
    return meta.to_dict()


# ── HELPERS ───────────────────────────────────────────────────────────────────

def _doc_id(project_id: int, path: str) -> str:
    key = f"{project_id}::{path}"
    return hashlib.md5(key.encode()).hexdigest()

def _now() -> str:
    return datetime.datetime.utcnow().isoformat() + "Z"

def _get_all_code_files(project, ref: str) -> list[str]:
    tree = project.repository_tree(recursive=True, ref=ref, all=True)
    return [item["path"] for item in tree if item["type"] == "blob" and "." in item["path"]]

def _get_changed_files(project, project_id: int, ref: str, db) -> list[str]:
    meta = db.collection("oracle_meta").document(str(project_id)).get()
    if not meta.exists:
        return _get_all_code_files(project, ref)
    last_ref = meta.to_dict().get("last_ref", "HEAD~1")
    try:
        compare = project.repository_compare(last_ref, ref)
        return [d["new_path"] for d in compare.get("diffs", []) if not d.get("deleted_file")]
    except Exception:
        return _get_all_code_files(project, ref)


# ── TOOL ENTRY POINTS ─────────────────────────────────────────────────────────

def handle_tool_call(tool_name: str, tool_input: dict) -> dict:
    handlers = {
        "oracle_search":           lambda i: {"results": oracle_search(**i)},
        "oracle_get_file":         lambda i: oracle_get_file(**i),
        "oracle_find_callers":     lambda i: {"callers": oracle_find_callers(**i)},
        "oracle_find_pattern":     lambda i: {"results": oracle_find_pattern(**i)},
        "oracle_get_changed_files":lambda i: {"files": oracle_get_changed_files(**i)},
        "oracle_get_stats":        lambda i: oracle_get_stats(**i),
        "oracle_index_repo":       lambda i: index_repository(**i),
    }
    handler = handlers.get(tool_name)
    if not handler:
        return {"error": f"Unknown tool: {tool_name}"}
    return handler(tool_input)


if __name__ == "__main__":
    import sys
    payload = json.load(sys.stdin)
    result  = handle_tool_call(payload["tool_name"], payload["tool_input"])
    print(json.dumps(result, default=str))
