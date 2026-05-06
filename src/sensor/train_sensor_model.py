import json
import sys
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import GridSearchCV, StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier
from sklearn.linear_model import LogisticRegression

sys.path.append(str(Path(__file__).resolve().parents[1]))
from config import MODEL_DIR, SENSOR_DATA_DIR, SENSOR_FEATURES, SENSOR_METADATA_PATH, SENSOR_MODEL_PATH


DATA_PATH = SENSOR_DATA_DIR / "starter_sensor_data.csv"
RANDOM_STATE = 42


def load_data(path: Path) -> tuple[pd.DataFrame, pd.Series]:
    if not path.exists():
        raise FileNotFoundError(
            f"Sensor dataset not found at {path}. Run generate_starter_sensor_data.py first."
        )

    data = pd.read_csv(path)
    missing = [column for column in SENSOR_FEATURES + ["label"] if column not in data.columns]
    if missing:
        raise ValueError(f"Dataset is missing required columns: {missing}")

    return data[SENSOR_FEATURES], data["label"]


def build_pipeline(model) -> Pipeline:
    return Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("model", model),
        ]
    )


def candidate_models() -> dict[str, tuple[Pipeline, dict[str, list]]]:
    return {
        "RandomForestClassifier": (
            build_pipeline(
                RandomForestClassifier(
                    class_weight="balanced",
                    random_state=RANDOM_STATE,
                )
            ),
            {
                "model__n_estimators": [150, 250, 400],
                "model__max_depth": [8, 12, None],
                "model__min_samples_leaf": [1, 3, 5],
            },
        ),
        "GradientBoostingClassifier": (
            build_pipeline(GradientBoostingClassifier(random_state=RANDOM_STATE)),
            {
                "model__n_estimators": [100, 200],
                "model__learning_rate": [0.05, 0.1],
                "model__max_depth": [2, 3],
            },
        ),
        "DecisionTreeClassifier": (
            build_pipeline(
                DecisionTreeClassifier(
                    class_weight="balanced",
                    random_state=RANDOM_STATE,
                )
            ),
            {
                "model__criterion": ["gini", "entropy"],
                "model__max_depth": [4, 8, 12, None],
                "model__min_samples_leaf": [1, 3, 5],
            },
        ),
        "LogisticRegression": (
            build_pipeline(
                LogisticRegression(
                    class_weight="balanced",
                    max_iter=2000,
                    random_state=RANDOM_STATE,
                )
            ),
            {
                "model__C": [0.1, 1.0, 10.0],
                "model__solver": ["lbfgs", "newton-cg"],
            },
        ),
    }


def model_parameters(pipeline: Pipeline) -> dict:
    model = pipeline.named_steps["model"]
    return {
        key: value
        for key, value in model.get_params().items()
        if isinstance(value, (str, int, float, bool, type(None)))
    }


def main() -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    x, y = load_data(DATA_PATH)

    x_train, x_test, y_train, y_test = train_test_split(
        x, y, test_size=0.2, stratify=y, random_state=RANDOM_STATE
    )
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
    labels = sorted(y.unique())
    results = []

    for model_name, (pipeline, param_grid) in candidate_models().items():
        search = GridSearchCV(
            estimator=pipeline,
            param_grid=param_grid,
            cv=cv,
            scoring="accuracy",
            n_jobs=1,
            refit=True,
        )
        search.fit(x_train, y_train)

        best_pipeline = search.best_estimator_
        y_pred = best_pipeline.predict(x_test)
        report = classification_report(y_test, y_pred, output_dict=True)
        matrix = confusion_matrix(y_test, y_pred, labels=labels).tolist()
        full_cv_scores = cross_val_score(best_pipeline, x, y, cv=cv, scoring="accuracy", n_jobs=1)

        results.append(
            {
                "model_type": model_name,
                "test_accuracy": report["accuracy"],
                "cross_validation_accuracy_mean": float(full_cv_scores.mean()),
                "cross_validation_accuracy_std": float(full_cv_scores.std()),
                "grid_search_best_score": float(search.best_score_),
                "best_params": search.best_params_,
                "final_model_parameters": model_parameters(best_pipeline),
                "confusion_matrix_labels": labels,
                "confusion_matrix": matrix,
                "classification_report": report,
                "pipeline": best_pipeline,
            }
        )

    best_result = sorted(
        results,
        key=lambda result: (
            result["cross_validation_accuracy_mean"],
            result["test_accuracy"],
            -result["cross_validation_accuracy_std"],
        ),
        reverse=True,
    )[0]
    best_pipeline = best_result["pipeline"]

    joblib.dump(best_pipeline, SENSOR_MODEL_PATH)
    serializable_results = [
        {key: value for key, value in result.items() if key != "pipeline"} for result in results
    ]
    metadata = {
        "model_type": best_result["model_type"],
        "selection_metric": "highest cross_validation_accuracy_mean, then test_accuracy",
        "features": SENSOR_FEATURES,
        "labels": labels,
        "test_accuracy": best_result["test_accuracy"],
        "cross_validation_accuracy_mean": best_result["cross_validation_accuracy_mean"],
        "cross_validation_accuracy_std": best_result["cross_validation_accuracy_std"],
        "best_params": best_result["best_params"],
        "final_model_parameters": best_result["final_model_parameters"],
        "confusion_matrix_labels": best_result["confusion_matrix_labels"],
        "confusion_matrix": best_result["confusion_matrix"],
        "classification_report": best_result["classification_report"],
        "model_comparison": serializable_results,
        "training_note": (
            "Starter model trained on generated data. Replace the CSV with real ESP32 "
            "sensor readings before using accuracy values in final reporting."
        ),
    }
    SENSOR_METADATA_PATH.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    print(f"Saved sensor model: {SENSOR_MODEL_PATH}")
    print(f"Saved metadata: {SENSOR_METADATA_PATH}")
    print("Model comparison:")
    for result in serializable_results:
        print(
            f"- {result['model_type']}: "
            f"test={result['test_accuracy']:.3f}, "
            f"cv={result['cross_validation_accuracy_mean']:.3f} "
            f"+/- {result['cross_validation_accuracy_std']:.3f}, "
            f"best_params={result['best_params']}"
        )
    print(f"Best model: {best_result['model_type']}")
    print(f"Best test accuracy: {best_result['test_accuracy']:.3f}")
    print(
        "Best CV accuracy: "
        f"{best_result['cross_validation_accuracy_mean']:.3f} "
        f"+/- {best_result['cross_validation_accuracy_std']:.3f}"
    )


if __name__ == "__main__":
    main()
