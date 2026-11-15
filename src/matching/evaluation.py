"""Deterministic M3 top-five ranking and entry-level MRR."""
from collections import defaultdict
from collections.abc import Sequence

from .contracts import EntryRow, LabelRow, PredictionRow, ScoreRow, validate_records

_CANDIDATE_COLUMNS = tuple(f'cand_{position}' for position in range(1, 6))


def rank_candidates(scores: Sequence[ScoreRow], entries: Sequence[EntryRow],
                    partition_by_id: dict[str, str]) -> list[PredictionRow]:
    """Rank scored candidates per entry and preserve entries without any scores."""
    validate_records('bibtex', list(entries))
    validate_records('scores', list(scores))

    candidates = {}
    for entry in entries:
        arxiv_id = entry['arxiv_id']
        if arxiv_id not in partition_by_id:
            raise ValueError(f'Entry publication {arxiv_id} is outside the split')
        candidates[arxiv_id, entry['citation_key']] = []
    for row in scores:
        key = row['arxiv_id'], row['citation_key']
        if key not in candidates:
            raise ValueError(f'Score has no registered entry: {key}')
        candidates[key].append((-row['score'], row['ref_arxiv_id']))

    predictions = []
    for (arxiv_id, citation_key), scored in sorted(candidates.items()):
        ranked = [ref_id for _, ref_id in sorted(scored)[:5]]
        ranked.extend([None] * (5 - len(ranked)))
        predictions.append({
            'arxiv_id': arxiv_id,
            'citation_key': citation_key,
            'partition': partition_by_id[arxiv_id],
            'groundtruth_arxiv_id': None,
            **dict(zip(_CANDIDATE_COLUMNS, ranked)),
        })
    validate_records('predictions', predictions)
    return predictions


def _summarize(count: int, rank_sum: float) -> dict:
    return {
        'mrr_at_5': rank_sum / count if count else None,
        'labeled_entries': count,
        'reciprocal_rank_sum': rank_sum,
    }


def evaluate_mrr(predictions: Sequence[PredictionRow], labels: Sequence[LabelRow],
                 test_ids: set[str]) -> dict:
    """Evaluate finalized labels for the requested publications, including no-match."""
    validate_records('predictions', list(predictions))
    validate_records('labels', list(labels))
    by_entry = {(row['arxiv_id'], row['citation_key']): row for row in predictions}
    counts = defaultdict(int)
    sums = defaultdict(float)

    for label in labels:
        if label['arxiv_id'] not in test_ids or label['status'] == 'PENDING':
            continue
        key = label['arxiv_id'], label['citation_key']
        if key not in by_entry:
            raise ValueError(f'Missing prediction for labeled entry: {key}')

        source = label['label_source']
        counts[source] += 1
        correct = label['groundtruth_arxiv_id']
        if correct is not None:
            for rank, column in enumerate(_CANDIDATE_COLUMNS, start=1):
                if by_entry[key][column] == correct:
                    sums[source] += 1.0 / rank
                    break

    return {
        **_summarize(sum(counts.values()), sum(sums.values())),
        'manual': _summarize(counts['manual'], sums['manual']),
        'automatic': _summarize(counts['automatic'], sums['automatic']),
    }
