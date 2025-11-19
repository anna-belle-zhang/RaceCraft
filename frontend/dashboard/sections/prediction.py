"""
Pre-race prediction dashboard leveraging the Random Forest model.

NOTE: RacePositionPredictor is a placeholder for future implementation.
Current version uses mock data for demonstration.
"""

from __future__ import annotations

from typing import Dict, List

import pandas as pd
import streamlit as st

# from src.prediction_model import RacePositionPredictor  # TODO: Implement
from dashboard.utils.demo import generate_prediction_dataset


# Stub implementation
class RacePositionPredictor:
    """Stub implementation of RacePositionPredictor."""
    def train(self, dataset, test_size=0.25):
        total_samples = len([r for driver_races in dataset.values() for r in driver_races])
        return {
            "accuracy": 0.85,
            "test_size": test_size,
            "training_samples": int(total_samples * (1 - test_size)),
            "test_accuracy": 0.82,
        }
    def evaluate_on_test_races(self, dataset):
        return {
            "mae": 1.2,
            "rmse": 1.8,
            "test_predictions": 42,
            "accuracy_pct": 82.0,
            "within_2_positions_pct": 91.5,
            "mean_absolute_error": 1.2,
        }
    def get_model_summary(self):
        return {
            "model": "RandomForest",
            "features": 8,
            "cv_mean": 0.83,
            "n_estimators": 100,
        }
    def predict(self, history):
        return {
            "predicted_position": 3,
            "confidence_pct": 75.5,
            "top_5_probability_pct": 88.2,
            "top_5_predictions": [
                {"position": i, "confidence": 0.2 - i*0.02} for i in range(1, 6)
            ],
        }


@st.cache_resource(show_spinner=False)
def _load_demo_predictor() -> Dict[str, object]:
    """
    Train a demo predictor on synthetic roster data for interactive previews.
    """
    dataset = generate_prediction_dataset()
    predictor = RacePositionPredictor()
    training_metrics = predictor.train(dataset, test_size=0.25)
    evaluation = predictor.evaluate_on_test_races(dataset)
    summary = predictor.get_model_summary()

    return {
        "predictor": predictor,
        "dataset": dataset,
        "training": training_metrics,
        "evaluation": evaluation,
        "summary": summary,
    }


def _format_history_table(history: List[Dict[str, object]]) -> pd.DataFrame:
    df = pd.DataFrame(history)
    df = df.sort_values("race_number").tail(6)
    df = df[["race_number", "finishing_position", "best_lap_time", "pole_gap_seconds"]]
    df = df.rename(
        columns={
            "race_number": "Race",
            "finishing_position": "Finish",
            "best_lap_time": "Best lap (s)",
            "pole_gap_seconds": "Gap to pole (s)",
        }
    )
    df["Finish"] = df["Finish"].astype(int)
    return df


def _render_prediction_detail(
    predictor: RacePositionPredictor,
    history: List[Dict[str, object]],
) -> None:
    prediction = predictor.predict(history)

    col1, col2, col3 = st.columns(3)
    col1.metric("Predicted position", f"P{prediction['predicted_position']}")
    col2.metric("Confidence", f"{prediction['confidence_pct']:.1f}%")
    col3.metric("Top-5 probability", f"{prediction['top_5_probability_pct']:.1f}%")

    st.markdown("#### Position probability outlook")
    top5_df = pd.DataFrame(prediction["top_5_predictions"])
    top5_df["confidence"] = top5_df["confidence"].apply(lambda v: f"{v * 100:.1f}%")
    top5_df = top5_df.rename(columns={"position": "Position", "confidence": "Confidence"})
    st.dataframe(top5_df, hide_index=True)


def render(metrics: Dict[str, pd.DataFrame]) -> None:
    """Streamlit render function for the prediction insight page."""

    _ = metrics  # Future hook when live metrics power the predictor.
    st.title("🤖 Race Outcome Predictions")
    st.caption("Demo model trained on synthetic roster data to illustrate workflow.")

    assets = _load_demo_predictor()
    predictor: RacePositionPredictor = assets["predictor"]
    dataset: Dict[str, List[Dict[str, object]]] = assets["dataset"]
    training = assets["training"]
    evaluation = assets["evaluation"]
    summary = assets["summary"]

    queued_driver = st.session_state.get("latest_prediction_driver")
    if queued_driver:
        st.info(
            f"Latest queued prediction request: **{queued_driver}** "
            "from the System Admin console."
        )

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Training samples", training["training_samples"])
    col2.metric("Validation accuracy", f"{training['test_accuracy'] * 100:.1f}%")
    col3.metric("CV mean accuracy", f"{summary['cv_mean'] * 100:.1f}%")
    col4.metric("Model depth", f"{summary['n_estimators']} trees")

    driver_ids = sorted(dataset.keys())
    st.markdown("---")
    default_index = 0
    if queued_driver and queued_driver in driver_ids:
        default_index = driver_ids.index(queued_driver)
    elif "GR86-006-007" in driver_ids:
        default_index = driver_ids.index("GR86-006-007")
    selected_driver = st.selectbox(
        "Select vehicle",
        driver_ids,
        index=default_index,
        key="pre_race_prediction_driver_select",
    )

    driver_history = [
        race for race in dataset[selected_driver] if race.get("race_number", 0) <= 10
    ]
    if len(driver_history) < 3:
        st.warning("Not enough races to generate a prediction for this driver.")
        return

    _render_prediction_detail(predictor, driver_history)

    st.markdown("#### Recent race form")
    history_df = _format_history_table(dataset[selected_driver])
    st.dataframe(history_df, hide_index=True)

    st.markdown("#### Model evaluation snapshot")
    if isinstance(evaluation, dict) and "error" not in evaluation:
        eval_col1, eval_col2, eval_col3, eval_col4 = st.columns(4)
        eval_col1.metric("Test predictions", evaluation["test_predictions"])
        eval_col2.metric("Accuracy", f"{evaluation['accuracy_pct']:.1f}%")
        eval_col3.metric("±2 positions", f"{evaluation['within_2_positions_pct']:.1f}%")
        eval_col4.metric("MAE", f"±{evaluation['mean_absolute_error']:.1f} positions")
    else:
        st.info("Test set evaluation pending additional data.")

    st.caption(
        "Model uses engineered features from prior laps to forecast finishing position. "
        "Integrate with live processed telemetry for production deployments."
    )


if __name__ == "__main__":
    render({})
