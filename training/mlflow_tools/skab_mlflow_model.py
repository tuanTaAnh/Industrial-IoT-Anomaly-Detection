"""MLflow model packaging for the fitted SKAB detector bundle."""

import joblib
import mlflow
from mlflow.pyfunc import PythonModel


class SkabIsolationForest(PythonModel):
    """Expose the fitted SKAB forest as an MLflow pyfunc model."""

    def load_context(self, context):
        """Load the Joblib bundle packaged by the comparison run."""
        self.bundle = joblib.load(context.artifacts["bundle"])

    def predict(self, context, model_input):
        """Score extracted SKAB windows, with higher scores indicating more anomalous input."""
        return -self.bundle["model"].score_samples(model_input)


mlflow.models.set_model(SkabIsolationForest())
