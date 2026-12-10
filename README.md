# Evaluation of the retriever

This folder holds the script and question sets used in the paper
"Engineering Intelligence Hub: Design and Preliminary Evaluation of a Repository-Aware Software Engineering Assistant".
Nothing in the platform code was changed for the evaluation.

## Files

| File | What it is |
|---|---|
| `EIH_evaluate.py` | Measures ingestion time, file-level retrieval (Hit@1, Hit@3, Hit@5, MRR@5) against a BM25 baseline, and citation line-range integrity. BM25 exists only in this script. |
| `new_questions.json` | Set B: 65 questions about EIH. Each item is `[question, answer_file, ""]`. Paths are relative to `backend/app/` (or start with `frontend/`). |
| `new_questions_C.json` | Set C: 60 short questions about 31 EIH files (at most two per file), same format. |

Sets A (30 EIH questions) and R (20 Requests questions) are listed inside `EIH_evaluate.py` and in the paper's appendix.
Sets B and C were written by one author and reviewed by the four other authors.

## How to run

Use a **separate fresh clone** of the repository (commit `313a6e6`) and of Requests v2.32.3.

```
python EIH_evaluate.py <backend_dir> <eih_repo> <requests_repo> [flask_repo]
```

Example (Windows):

```
set EIH_NEW_QUESTIONS=new_questions.json,new_questions_C.json
python EIH_evaluate.py Engineering_Intelligence_Hub\backend Engineering_Intelligence_Hub requests > result_hash.json
set EMBEDDING_PROVIDER=sentence-transformers
python EIH_evaluate.py Engineering_Intelligence_Hub\backend Engineering_Intelligence_Hub requests > result_neural.json
```

* Without `EMBEDDING_PROVIDER`, the offline hashed embeddings are used. With `sentence-transformers`, the model `all-MiniLM-L6-v2` is used; the script stops with a message if the model cannot be loaded, so it never falls back to hashing silently.
* `EIH_NEW_QUESTIONS` takes one or more question files separated by commas; the results appear as `retrieval_new`, `retrieval_new2`, and so on.
* In the neural run, the key `hash_vector` in the output holds the neural vectors alone (no re-ranking rules), and `retriever` holds the neural vectors plus the rules.

## Important: clean before every run

A run writes generated folders (`chroma_db`, `data`, `workspaces`, `cloned_repos`) inside `backend/`, which is inside the scanned repository. The next run would index them and change the results.
Run `git clean -fdxq` inside each repository before every run. This deletes all untracked and ignored files, so do it only in a throw-away clone.
