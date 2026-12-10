import abc

class IRecommendationService(abc.ABC):
    @abc.abstractmethod
    def get_recommendations(self, user, limit):
        pass
