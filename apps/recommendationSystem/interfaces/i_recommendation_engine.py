import abc

class IRecommendationEngine(abc.ABC):
    @abc.abstractmethod
    def recommend(self, user, limit=10):
        pass