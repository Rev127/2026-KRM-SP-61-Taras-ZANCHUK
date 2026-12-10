from apps.recommendationSystem.interfaces.i_regression_model import IRegressionModel
from django.conf import settings
import joblib
from pathlib import Path

class GradientBoostingRecommendationModel(IRegressionModel):
    def __init__(self, model):
        self.__model = model

    def predict(self, features):
        return self.__model.predict(features)