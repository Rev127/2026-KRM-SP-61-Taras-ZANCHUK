import abc


class ICandidateSource(abc.ABC):
    @abc.abstractmethod
    def get_candidates(self, user, limit):
        pass