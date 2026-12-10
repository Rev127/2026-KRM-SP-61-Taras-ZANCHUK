
from unittest.mock import Mock

import numpy as np

from django.contrib.auth import get_user_model
from django.test import TestCase

from sklearn.preprocessing import MultiLabelBinarizer
from sklearn.feature_extraction.text import TfidfVectorizer

from apps.mediaProducts.models import Work, Genre, Author
from apps.user.models import TrackedWork

from apps.recommendationSystem.services.candidate_generator import CandidateGenerator
from apps.recommendationSystem.services.content_candidate_source import ContentCandidateSource
from apps.recommendationSystem.services.popularity_source import PopularityCandidateSource
from apps.recommendationSystem.services.genre_mapper import GenreMapper
from apps.recommendationSystem.services.user_profile_builder import UserProfileBuilder
from apps.recommendationSystem.services.features_builder import FeaturesBuilder
from apps.recommendationSystem.services.strategy_elector import StrategySelector
from apps.recommendationSystem.services.recommendation_engine import RecommendationEngine
from apps.recommendationSystem.services.recommendation_service import RecommendationService


class RecommendationEngineIntegrationTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.current_user = User.objects.create_user(
            username="integration_user",
            password="test_password"
        )
        cls.other_user = User.objects.create_user(
            username="integration_neighbor",
            password="test_password"
        )

        cls.author = Author.objects.create(
            name="Test Author"
        )
        cls.action = Genre.objects.create(
            name="Action",
            ml_name="Action"
        )

    def setUp(self):
        # 42 жанрові ознаки, як у робочій моделі
        genres = ["Action"] + [
            f"Genre{i:02d}" for i in range(41)
        ]

        mlb = MultiLabelBinarizer()
        mlb.fit([genres])

        # Тестовий TF-IDF із 5000 ознак
        vocabulary_text = " ".join(
            f"term{i:04d}" for i in range(5000)
        )

        tfidf = TfidfVectorizer()
        tfidf.fit([vocabulary_text])

        mapper = GenreMapper(mlb)

        profile_builder = UserProfileBuilder(
            genre_mapper=mapper
        )

        features_builder = FeaturesBuilder(
            tfidf=tfidf,
            genre_mapper=mapper
        )

        works = Work.objects.all()

        content_source = ContentCandidateSource(
            works=works,
            tracked_work_model=TrackedWork
        )

        candidate_generator = CandidateGenerator([
            content_source
        ])

        popularity_source = PopularityCandidateSource(
            works=works,
            tracked_work_model=TrackedWork
        )

        # Мокаємо лише ML-моделі
        self.linear_model = Mock()
        self.gb_model = Mock()

        strategy_selector = StrategySelector(
            strategies=[
                (3, self.linear_model),
                (10, self.gb_model)
            ]
        )

        self.engine = RecommendationEngine(
            candidate_generator=candidate_generator,
            user_profile_builder=profile_builder,
            features_builder=features_builder,
            tracked_work_model=TrackedWork,
            strategy_selector=strategy_selector,
            popularity_source=popularity_source,
            candidate_limit=10
        )

        self.service = RecommendationService(self.engine)

    def create_work(self, title):
        work = Work.objects.create(
            title=title,
            author=self.author,
            ml_description="term0001 term0002"
        )
        work.genre.add(self.action)
        return work

    def rate_work(self, work, rating, user=None):
        return TrackedWork.objects.create(
            user=user or self.current_user,
            work=work,
            rating=rating
        )

    def create_history(self, ratings=(9, 8, 7)):
        for index, rating in enumerate(ratings):
            work = self.create_work(f"Rated Anime {index}")
            self.rate_work(work, rating)

    def test_recommend_predicts_once_and_sorts_top_n(self):
        self.create_history()

        w1 = self.create_work("Candidate A")
        w2 = self.create_work("Candidate B")
        w3 = self.create_work("Candidate C")

        self.linear_model.predict.return_value = np.array([
            7.9, 9.1, 8.3
        ])

        result = self.service.get_recommendations(
            user=self.current_user,
            limit=2
        )

        self.assertEqual(
            [work.pk for work, _ in result],
            [w2.pk, w3.pk]
        )

        self.assertEqual(
            [rating for _, rating in result],
            [9.1, 8.3]
        )

        self.linear_model.predict.assert_called_once()
        self.gb_model.predict.assert_not_called()

        X = self.linear_model.predict.call_args.args[0]
        self.assertEqual(X.shape, (3, 5084))

    def test_cold_start_uses_popularity_and_excludes_tracked(self):
        tracked = self.create_work("Already Tracked")
        candidate = self.create_work("Popular Anime")

        self.rate_work(tracked, 8)
        self.rate_work(
            candidate, 9, user=self.other_user
        )

        result = self.service.get_recommendations(
            user=self.current_user,
            limit=2
        )

        self.assertEqual(
            [(work.pk, rating) for work, rating in result],
            [(candidate.pk, None)]
        )

        self.linear_model.predict.assert_not_called()
        self.gb_model.predict.assert_not_called()

    def test_empty_candidate_list_uses_popularity(self):
        # Низькі оцінки не створюють позитивної
        # жанрової спорідненості в ContentCandidateSource
        self.create_history((2, 3, 4))

        candidate = self.create_work("Fallback Anime")

        result = self.service.get_recommendations(
            user=self.current_user,
            limit=1
        )

        self.assertEqual(
            [(work.pk, rating) for work, rating in result],
            [(candidate.pk, None)]
        )

        self.linear_model.predict.assert_not_called()

    def test_invalid_model_prediction_is_rejected(self):
        self.create_history()
        self.create_work("Candidate A")

        self.linear_model.predict.return_value = np.array([
            np.nan
        ])

        with self.assertRaisesRegex(
            ValueError, "некоректні прогнози"
        ):
            self.service.get_recommendations(
                user=self.current_user,
                limit=1
            )

    def test_wrong_number_of_predictions_is_rejected(self):
        self.create_history()

        self.create_work("Candidate A")
        self.create_work("Candidate B")

        self.linear_model.predict.return_value = np.array([
            8.0
        ])

        with self.assertRaisesRegex(
            ValueError, "Кількість прогнозів"
        ):
            self.service.get_recommendations(
                user=self.current_user,
                limit=2
            )

    def test_nonpositive_top_n_returns_empty_without_queries(self):
        with self.assertNumQueries(0):
            result = self.service.get_recommendations(
                user=self.current_user,
                limit=0
            )

        self.assertEqual(result, [])
        self.linear_model.predict.assert_not_called()
