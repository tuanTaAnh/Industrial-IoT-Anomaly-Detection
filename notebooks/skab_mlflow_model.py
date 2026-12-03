"""MLflow model packaging for the fitted SKAB detector bundle."""

import joblib
import mlflow
from mlflow.pyfunc import PythonModel


class SkabIsolationForest(PythonModel):
    def load_context(self, context):
        self.bundle = joblib.load(context.artifacts["bundle"])

    def predict(self, context, model_input):
        """Return anomaly scores for already-extracted SKAB windows."""
        return -self.bundle["model"].score_samples(model_input)


mlflow.models.set_model(SkabIsolationForest())
