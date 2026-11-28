"""M3 baseline and supervised pair scoring on the shared record types."""
from collections.abc import Sequence
from dataclasses import replace
from itertools import groupby
from pathlib import Path
from tempfile import NamedTemporaryFile

from .contracts import (
    CONTRACT_VERSION,
    FEATURE_COLUMNS,
    FEATURE_COLUMNS_V2,
    FeatureRow,
    ModelBundle,
    ModelConfig,
    ScoreRow,
    TrainingRow,
    validate_records,
)

_MODEL_DEFAULTS = {
    'logistic_regression': {'solver': 'lbfgs', 'C': 1.0, 'max_iter': 1000},
    'xgboost_classifier': {'n_estimators': 50, 'max_depth': 3, 'learning_rate': 0.1,
                           'tree_method': 'hist', 'device': 'cpu', 'n_jobs': 1},
    'lambdamart': {'n_estimators': 50, 'max_depth': 3, 'learning_rate': 0.1,
                   'tree_method': 'hist', 'device': 'cpu', 'n_jobs': 1},
    'extra_trees': {'n_estimators': 72, 'max_depth': 14, 'min_samples_leaf': 4,
                    'max_features': 1.0, 'n_jobs': 1},
    'hist_gradient': {'max_iter': 140, 'learning_rate': 0.08, 'max_leaf_nodes': 15,
                      'early_stopping': False},
    'categorical_nb': {'alpha': 1.0},
}


def _discretize_for_categorical_nb(matrix):
    import numpy as np

    arr = np.asarray(matrix, dtype=float)
    clipped = np.clip(arr, -1.0, 2.0)
    return np.where(clipped < 0.0, 0, np.minimum(21, np.rint(clipped * 10.0).astype(int) + 1))


def _key(row: FeatureRow) -> tuple[str, str, str]:
    return row['arxiv_id'], row['citation_key'], row['ref_arxiv_id']


def _score_rows(rows: Sequence[FeatureRow], values) -> list[ScoreRow]:
    scores = [dict(arxiv_id=row['arxiv_id'], citation_key=row['citation_key'],
                   ref_arxiv_id=row['ref_arxiv_id'], score=float(value))
              for row, value in zip(rows, values, strict=True)]
    validate_records('scores', scores)
    return scores


def baseline_scores(rows: Sequence[FeatureRow]) -> list[ScoreRow]:
    """Score positive ID signals ahead of all title/author-only matches."""
    validate_records('features', list(rows))
    return _score_rows(rows, (2 * (row['arxiv_id_signal'] == 1)
                              + 0.7 * row['title_jaccard'] + 0.3 * row['author_jaccard']
                              for row in rows))


def _feature_matrix(rows: Sequence[FeatureRow], columns: tuple[str, ...]):
    import numpy as np

    return np.asarray([[row[column] for column in columns] for row in rows], dtype=float)


def _resolve_config(config: ModelConfig) -> ModelConfig:
    if config.kind not in _MODEL_DEFAULTS:
        raise ValueError(f'Unsupported model kind: {config.kind!r}')
    columns = tuple(config.feature_columns)
    if not columns or len(set(columns)) != len(columns) or not set(columns) <= set(FEATURE_COLUMNS_V2):
        raise ValueError('feature_columns must be a nonempty, unique subset of FEATURE_COLUMNS or FEATURE_COLUMNS_V2')
    if config.class_weight not in (None, 'balanced'):
        raise ValueError('class_weight must be None or balanced')
    if config.kind == 'lambdamart' and config.class_weight is not None:
        raise ValueError('LambdaMART has query weights, not binary class weights')

    reserved = {'random_state', 'seed', 'class_weight', 'objective', 'early_stopping_rounds',
                'callbacks', 'scale_pos_weight'} & config.parameters.keys()
    if reserved:
        raise ValueError(f'Use the model configuration fields and fixed objective: {sorted(reserved)}')
    return replace(config, feature_columns=columns,
                   parameters={**_MODEL_DEFAULTS[config.kind], **config.parameters})


def _training_groups(train: Sequence[TrainingRow]) -> tuple[list[TrainingRow], list[int], bool]:
    ordered = sorted(train, key=_key)
    query_ids = []
    has_preference = False
    for query_id, (key, group) in enumerate(groupby(ordered, key=lambda row: _key(row)[:2])):
        labels = [row['label'] for row in group]
        if sum(labels) > 1:
            raise ValueError(f'Training entry has more than one positive candidate: {key}')
        has_preference = has_preference or (1 in labels and 0 in labels)
        query_ids.extend([query_id] * len(labels))
    return ordered, query_ids, has_preference


def fit_model(train: Sequence[TrainingRow], config: ModelConfig) -> ModelBundle:
    """Fit using only caller-selected train pairs with finalized binary labels."""
    validate_records('training', list(train))
    config = _resolve_config(config)
    if {row['label'] for row in train} != {0, 1}:
        raise ValueError('Training requires both classes (labels 0 and 1)')
    ordered, query_ids, has_preference = _training_groups(train)
    labels = [row['label'] for row in ordered]
    parameters = config.parameters
    matrix = _feature_matrix(ordered, config.feature_columns)

    if config.kind == 'logistic_regression':
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler

        estimator = Pipeline([
            ('scaler', StandardScaler()),
            ('clf', LogisticRegression(random_state=config.random_state,
                                       class_weight=config.class_weight, **parameters)),
        ])
        estimator.fit(matrix, labels)
    elif config.kind == 'extra_trees':
        from sklearn.ensemble import ExtraTreesClassifier

        estimator = ExtraTreesClassifier(random_state=config.random_state,
                                         class_weight=config.class_weight, **parameters)
        estimator.fit(matrix, labels)
    elif config.kind == 'hist_gradient':
        from sklearn.ensemble import HistGradientBoostingClassifier

        estimator = HistGradientBoostingClassifier(random_state=config.random_state,
                                                   class_weight=config.class_weight, **parameters)
        estimator.fit(matrix, labels)
    elif config.kind == 'categorical_nb':
        from sklearn.naive_bayes import CategoricalNB
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import FunctionTransformer
        from sklearn.utils.class_weight import compute_sample_weight

        weights = compute_sample_weight(config.class_weight, labels) if config.class_weight else None
        estimator = Pipeline([
            ('bin', FunctionTransformer(_discretize_for_categorical_nb, validate=False)),
            ('clf', CategoricalNB(min_categories=22, **parameters)),
        ])
        estimator.fit(matrix, labels, clf__sample_weight=weights)
    elif config.kind == 'xgboost_classifier':
        from sklearn.utils.class_weight import compute_sample_weight
        try:
            from xgboost import XGBClassifier
        except ImportError as exc:
            raise ImportError(f'xgboost is required for model kind {config.kind!r}') from exc

        weights = compute_sample_weight(config.class_weight, labels) if config.class_weight else None
        estimator = XGBClassifier(objective='binary:logistic', random_state=config.random_state,
                                  **parameters)
        estimator.fit(matrix, labels, sample_weight=weights)
    else:
        try:
            from xgboost import XGBRanker
        except ImportError as exc:
            raise ImportError(f'xgboost is required for model kind {config.kind!r}') from exc

        if not has_preference:
            raise ValueError('LambdaMART requires a query with a positive and a negative candidate')
        estimator = XGBRanker(objective='rank:ndcg', random_state=config.random_state, **parameters)
        estimator.fit(matrix, labels, qid=query_ids)
    return ModelBundle(estimator=estimator, feature_columns=config.feature_columns, config=config)


def _validate_bundle(model: ModelBundle) -> None:
    if not isinstance(model, ModelBundle) or model.contract_version != CONTRACT_VERSION:
        raise ValueError(f'Expected a ModelBundle for {CONTRACT_VERSION}')
    if model.feature_columns != _resolve_config(model.config).feature_columns:
        raise ValueError('Model bundle feature_columns do not match its config')


def score_pairs(model: ModelBundle, rows: Sequence[FeatureRow]) -> list[ScoreRow]:
    """Return one finite score per feature row in its original order."""
    _validate_bundle(model)
    validate_records('features', list(rows))
    if not rows:
        return []
    matrix = _feature_matrix(rows, model.feature_columns)
    if model.config.kind == 'lambdamart':
        values = model.estimator.predict(matrix)
    else:
        positive_column = list(model.estimator.classes_).index(1)
        values = model.estimator.predict_proba(matrix)[:, positive_column]
    return _score_rows(rows, values)


def save_model_bundle(model: ModelBundle, destination: Path) -> Path:
    """Persist the estimator and its config together for reuse by the team."""
    import joblib

    _validate_bundle(model)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, suffix='.joblib', delete=False) as handle:
        temporary = Path(handle.name)
    try:
        joblib.dump(model, temporary, compress=3)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def load_model_bundle(path: Path) -> ModelBundle:
    """Load a bundle made by the team in a matching environment. Trust the source."""
    import joblib

    model = joblib.load(path)
    _validate_bundle(model)
    return model
