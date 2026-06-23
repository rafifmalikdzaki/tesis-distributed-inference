"""Random Forest binary IDS classifier trainer."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support, roc_auc_score

from modular_inference.training.interfaces import Trainer

_NON_FEATURE = frozenset({
    "label", "ts", "flow_id",
    "attack_category", "attack_subcategory", "attack_name", "attack_reference",
})


def _prepare(df: pd.DataFrame, label_col: str) -> Tuple[pd.DataFrame, pd.Series, List[str]]:
    if label_col not in df.columns:
        raise ValueError(f"Missing label column: '{label_col}'")
    feature_cols = [c for c in df.columns if c not in _NON_FEATURE and c != label_col]
    if not feature_cols:
        raise ValueError("No feature columns available for training")
    X = df[feature_cols].apply(pd.to_numeric, errors="coerce").fillna(0.0)
    y = df[label_col].astype(int)
    return X, y, feature_cols


class RandomForestTrainer(Trainer):
    """Train a balanced Random Forest binary classifier."""

    def __init__(
        self,
        n_estimators: int = 200,
        max_depth: int | None = None,
        random_state: int = 42,
        n_jobs: int = -1,
    ) -> None:
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.random_state = random_state
        self.n_jobs = n_jobs

    def train(
        self,
        train_df: pd.DataFrame,
        test_df: pd.DataFrame,
        label_col: str = "label",
    ) -> Tuple[Any, Dict[str, Any], List[str]]:
        X_train, y_train, feature_cols = _prepare(train_df, label_col)
        X_test,  y_test,  _            = _prepare(test_df,  label_col)

        if y_train.nunique() < 2:
            raise ValueError("Training set must contain both benign and attack labels")

        model = RandomForestClassifier(
            n_estimators=self.n_estimators,
            max_depth=self.max_depth,
            class_weight="balanced",
            random_state=self.random_state,
            n_jobs=self.n_jobs,
        )
        model.fit(X_train, y_train)

        y_pred = model.predict(X_test)
        y_prob = model.predict_proba(X_test)[:, 1]
        prec, rec, f1, _ = precision_recall_fscore_support(
            y_test, y_pred, average="binary", zero_division=0
        )
        tn, fp, fn, tp = confusion_matrix(y_test, y_pred, labels=[0, 1]).ravel()
        metrics: Dict[str, Any] = {
            "precision":      float(prec),
            "recall":         float(rec),
            "f1_score":       float(f1),
            "true_positive":  int(tp),
            "false_positive": int(fp),
            "true_negative":  int(tn),
            "false_negative": int(fn),
        }
        if len(set(y_test.tolist())) > 1:
            metrics["roc_auc"] = float(roc_auc_score(y_test, y_prob))

        return model, metrics, feature_cols
