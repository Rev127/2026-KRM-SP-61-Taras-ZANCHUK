"""Import MyAnimeList anime_with_synopsis.csv into Work and Genre.

Place this file at <installed Django app>/management/commands/import_anime.py.
Adjust only the import of Work/Genre/Author to match your project.
"""

import ast
import csv
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

# TODO: change to the Django application that contains these three models.
from apps.mediaProducts.models import Author, Genre, Work


def parse_genres(raw):
    """Parse either ['Action', 'Fantasy'] or 'Action, Fantasy'."""
    raw = (raw or "").strip()
    if raw.lower() in {"", "unknown", "nan", "none", "[]"}:
        return []

    if raw.startswith("["):
        try:
            value = ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            value = None
        if isinstance(value, (list, tuple)):
            return [str(item).strip() for item in value if str(item).strip()]

    return [
        part.strip().strip("\"'")
        for part in raw.split(",")
        if part.strip().strip("\"'")
    ]


class Command(BaseCommand):
    help = "Імпортує Work і Genre з anime_with_synopsis.csv"

    def add_arguments(self, parser):
        parser.add_argument("csv_path", type=Path)
        parser.add_argument("--limit", type=int, default=1000)
        parser.add_argument(
            "--mlb", type=Path, default=None,
            help="Необов'язковий шлях до збереженого MultiLabelBinarizer; "
                 "жанри поза класами моделі будуть пропущені"
        )

    def handle(self, *args, **options):
        path = options["csv_path"]
        limit = options["limit"]
        if not path.is_file():
            raise CommandError(f"CSV не знайдено: {path}")
        if limit <= 0:
            raise CommandError("--limit має бути більшим за нуль")

        known_genres = None
        if options["mlb"] is not None:
            if not options["mlb"].is_file():
                raise CommandError(f"MLB-файл не знайдено: {options['mlb']}")
            import joblib
            mlb = joblib.load(options["mlb"])  # Only load your trusted artifacts.
            known_genres = set(mlb.classes_)

        # A required Work.author must be supplied, even when the CSV has no author.
        unknown_author = Author.objects.filter(name="Невідомий автор").first()
        if unknown_author is None:
            unknown_author = Author.objects.create(name="Невідомий автор")

        genre_cache = {
            genre.ml_name: genre
            for genre in Genre.objects.exclude(ml_name__isnull=True).exclude(ml_name="")
        }
        created = updated = skipped = 0

        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            required = {"MAL_ID", "Name", "Genres", "sypnopsis"}
            missing = required.difference(reader.fieldnames or [])
            if missing:
                raise CommandError(f"Немає колонок CSV: {', '.join(sorted(missing))}")

            for index, row in enumerate(reader):
                if created + updated >= limit:
                    break

                try:
                    mal_id = int(row["MAL_ID"])
                except (TypeError, ValueError) as error:
                    skipped += 1
                    if index < 5:
                        self.stdout.write(f"SKIP ID: {error}")
                    continue

                title = (row.get("Name") or "").strip()
                synopsis = (row.get("sypnopsis") or "").strip()

                if not title or not synopsis or synopsis.lower() in {"unknown", "nan"}:
                    skipped += 1
                    if index < 5:
                        self.stdout.write(
                            f"SKIP DESCRIPTION: {title!r}, {synopsis[:50]!r}"
                        )
                    continue

                genre_names = list(dict.fromkeys(
                    parse_genres(row.get("Genres"))
                ))

                if known_genres is not None:
                    genre_names = [
                        genre for genre in genre_names
                        if genre in known_genres
                    ]

                if index < 5:
                    self.stdout.write(
                        f"PASSED: {title}, genres={genre_names}"
                    )

                with transaction.atomic():
                    # link is deliberately stable for repeated imports.
                    link = f"mal-{mal_id}"
                    work, was_created = Work.objects.get_or_create(
                        link=link,
                        defaults={
                            "title": title[:255],
                            "description": synopsis,
                            "ml_description": synopsis,
                            "author": unknown_author,
                        },
                    )

                    if not was_created:
                        changed_fields = []
                        if work.ml_description != synopsis:
                            work.ml_description = synopsis
                            changed_fields.append("ml_description")
                        if not work.description:
                            work.description = synopsis
                            changed_fields.append("description")
                        if changed_fields:
                            work.save(update_fields=changed_fields)

                    genres = []
                    for english_name in genre_names:
                        genre = genre_cache.get(english_name)
                        if genre is None:
                            genre = Genre.objects.create(
                                name=english_name[:50],
                                ml_name=english_name[:50],
                            )
                            genre_cache[english_name] = genre
                        genres.append(genre)
                    if genres:
                        work.genre.add(*genres)

                if was_created:
                    created += 1
                else:
                    updated += 1

        self.stdout.write(self.style.SUCCESS(
            f"Створено: {created}; знайдено/оновлено: {updated}; пропущено: {skipped}"
        ))
