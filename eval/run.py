import asyncio
import json
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import delete

from app.database import AsyncSessionLocal
from app.models import Chunks, Jobs
from app.services.embedder import generate_embeddings
from app.services.reranker_service import rerank
from app.services.retrieval_stages import (
	KEYWORD_CANDIDATE_LIMIT,
	VECTOR_CANDIDATE_LIMIT,
	VECTOR_DISTANCE_THRESHOLD,
	retrieve_keyword,
	retrieve_vector,
)
from app.utils.retrieval_utils import reciprocal_rank_fusion

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = ROOT / "eval" / "corpora" / "v2"
RESULT_DIR = ROOT / "eval" / "results"
JOB_ID = "eval-corpus-v2"
RERANK_LIMIT = 20
RESULT_LIMIT = 5
RRF_K = 60


def load_jsonl(path: Path) -> list[dict]:
	return [json.loads(line) for line in path.read_text().splitlines() if line]


def as_list(vector) -> list[float]:
	return vector.tolist() if hasattr(vector, "tolist") else list(vector)


async def seed_corpus(corpus: list[dict]) -> dict[str, int]:
	texts = [row["text"] for row in corpus]
	embeddings = [as_list(vector) for vector in generate_embeddings(texts)]
	chunk_ids = {}

	async with AsyncSessionLocal() as db, db.begin():
		await db.execute(delete(Chunks).where(Chunks.job_id == JOB_ID))
		await db.execute(delete(Jobs).where(Jobs.job_id == JOB_ID))
		source_count = len({row["source_filename"] for row in corpus})
		db.add(
			Jobs(
				job_id=JOB_ID,
				owner_token="evaluation-only",
				total_files=source_count,
				succeeded=source_count,
				failed_files=[],
				status="Success",
			)
		)
		await db.flush()

		chunks = []
		for row, embedding in zip(corpus, embeddings, strict=True):
			chunk = Chunks(
				job_id=JOB_ID,
				source_filename=row["source_filename"],
				chunk_text=row["text"],
				embedding=embedding,
			)
			chunks.append(chunk)
			db.add(chunk)

		await db.flush()
		chunk_ids = {
			row["chunk_key"]: chunk.id
			for row, chunk in zip(corpus, chunks, strict=True)
		}

	return chunk_ids


def chunk_key_map(corpus: list[dict], chunk_ids: dict[str, int]) -> dict[int, str]:
	return {chunk_ids[row["chunk_key"]]: row["chunk_key"] for row in corpus}


def keys_for_results(results, id_to_key: dict[int, str]) -> list[str]:
	keys = []
	for result in results:
		chunk = result["chunk"] if isinstance(result, dict) else result
		key = id_to_key.get(chunk.id)
		if key is not None:
			keys.append(key)
	return keys


def vector_first_union(vector_results: list[Chunks], keyword_results: list[Chunks]):
	union = []
	seen = set()
	for chunk in [*vector_results, *keyword_results]:
		if chunk.id in seen:
			continue
		seen.add(chunk.id)
		union.append({"chunk_id": chunk.id, "chunk": chunk, "rrf_score": None})
	return union


def ranking_metrics(questions: list[dict], rankings: dict[str, dict[str, list[str]]]):
	answerable = [
		question
		for question in questions
		if question["answerable"] and question["relevant_chunk_keys"]
	]
	metrics = {}
	for variant, per_question in rankings.items():
		recalls = []
		reciprocal_ranks = []
		for question in answerable:
			relevant = set(question["relevant_chunk_keys"])
			top_five = per_question[question["question_id"]][:RESULT_LIMIT]
			recalls.append(len(relevant.intersection(top_five)) / len(relevant))
			first_rank = next(
				(rank for rank, key in enumerate(top_five, start=1) if key in relevant),
				None,
			)
			reciprocal_ranks.append(1 / first_rank if first_rank else 0.0)
		metrics[variant] = {
			"answerable_question_count": len(answerable),
			"recall_at_5": statistics.mean(recalls) if recalls else None,
			"mrr": statistics.mean(reciprocal_ranks) if reciprocal_ranks else None,
		}
	return metrics


async def evaluate_question(question: dict, id_to_key: dict[int, str]):
	timings = {}
	started = time.perf_counter()
	query_embedding = as_list(generate_embeddings(question["query"]))
	timings["query_embedding_ms"] = (time.perf_counter() - started) * 1000

	async with AsyncSessionLocal() as db:
		started = time.perf_counter()
		vector_results = await retrieve_vector(
			query_embedding=query_embedding, job_id=JOB_ID, db=db
		)
		timings["vector_search_ms"] = (time.perf_counter() - started) * 1000

		started = time.perf_counter()
		keyword_results = await retrieve_keyword(
			query=question["query"], job_id=JOB_ID, db=db
		)
		timings["keyword_search_ms"] = (time.perf_counter() - started) * 1000

	started = time.perf_counter()
	pre_rrf = vector_first_union(vector_results, keyword_results)
	timings["vector_first_union_ms"] = (time.perf_counter() - started) * 1000

	started = time.perf_counter()
	fused = reciprocal_rank_fusion([vector_results, keyword_results], k=RRF_K)
	timings["rrf_ms"] = (time.perf_counter() - started) * 1000

	started = time.perf_counter()
	pre_rrf_reranked = rerank(question["query"], pre_rrf)
	timings["vector_first_rerank_ms"] = (time.perf_counter() - started) * 1000

	started = time.perf_counter()
	rrf_reranked = rerank(question["query"], fused) if fused else []
	timings["rrf_rerank_ms"] = (time.perf_counter() - started) * 1000

	rankings = {
		"vector_only": keys_for_results(vector_results, id_to_key),
		"keyword_only": keys_for_results(keyword_results, id_to_key),
		"vector_first_union": keys_for_results(pre_rrf, id_to_key),
		"rrf": keys_for_results(fused, id_to_key),
		"vector_first_reranked": keys_for_results(pre_rrf_reranked, id_to_key),
		"rrf_reranked": keys_for_results(rrf_reranked, id_to_key),
	}
	return {
		"question_id": question["question_id"],
		"answerable": question["answerable"],
		"evidence_strength": question["evidence_strength"],
		"relevant_chunk_keys": question["relevant_chunk_keys"],
		"rankings": rankings,
		"candidate_counts": {
			"vector": len(vector_results),
			"keyword": len(keyword_results),
			"vector_first_union": len(pre_rrf),
			"rrf_union": len(fused),
		},
		"latency_ms": timings,
		"manual_review": {
			"answer_correct": None,
			"citation_correct": None,
			"abstention_correct": None,
			"notes": "Pending manual review; no generation result was scored by this runner.",
		},
	}


async def main():
	corpus = load_jsonl(FIXTURE_DIR / "corpus.jsonl")
	questions = load_jsonl(FIXTURE_DIR / "questions.jsonl")

	# Warm model caches before collecting per-question timings.
	generate_embeddings("evaluation warmup")
	chunk_ids = await seed_corpus(corpus)
	id_to_key = chunk_key_map(corpus, chunk_ids)

	results = [
		await evaluate_question(question, id_to_key) for question in questions
	]
	variant_rankings = {
		variant: {
			row["question_id"]: row["rankings"][variant] for row in results
		}
		for variant in results[0]["rankings"]
	}
	stage_names = results[0]["latency_ms"]
	mean_latency_ms = {
		stage: statistics.mean(row["latency_ms"][stage] for row in results)
		for stage in stage_names
	}

	report = {
		"run_at_utc": datetime.now(UTC).isoformat(),
		"corpus_version": "v2",
		"corpus_chunk_count": len(corpus),
		"question_count": len(questions),
		"settings": {
			"embedding_model": "BAAI/bge-base-en-v1.5",
			"embedding_dimensions": 768,
			"chunking": "Synthetic fixture passages used directly as chunks; no runtime rechunking",
			"vector_distance_metric": "cosine",
			"vector_distance_limit_exclusive": VECTOR_DISTANCE_THRESHOLD,
			"vector_candidate_limit": VECTOR_CANDIDATE_LIMIT,
			"keyword_candidate_limit": KEYWORD_CANDIDATE_LIMIT,
			"keyword_language": "english",
			"rrf_k": RRF_K,
			"rrf_rank_indexing": "zero-based",
			"reranker_model": "cross-encoder/ms-marco-MiniLM-L6-v2",
			"rerank_candidate_limit": RERANK_LIMIT,
			"result_limit": RESULT_LIMIT,
			"job_id": JOB_ID,
		},
		"aggregate_latency_mean_ms": mean_latency_ms,
		"metrics": ranking_metrics(questions, variant_rankings),
		"questions": results,
		"manual_review_summary": {
			"status": "pending",
			"note": "Review answer/citation correctness and abstention manually; this retrieval-only run does not generate answers.",
		},
	}

	RESULT_DIR.mkdir(parents=True, exist_ok=True)
	output_path = RESULT_DIR / "v2-latest.json"
	output_path.write_text(json.dumps(report, indent=2) + "\n")
	print(f"Wrote evaluation report: {output_path.relative_to(ROOT)}")
	print(json.dumps(report["metrics"], indent=2))


if __name__ == "__main__":
	asyncio.run(main())
