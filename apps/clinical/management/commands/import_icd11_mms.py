import html
import re
import time
import json
from collections import deque
from pathlib import Path
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.clinical.models import ICD11CatalogueEntry
from apps.clinical.services.who_icd11 import _get_access_token


MAX_ENTITIES = 100000
MAX_DEPTH = 40
WORKERS = 4
BATCH_SIZE = 250


def label_value(value):
    if isinstance(value, dict):
        value = value.get("@value", "")
    if not isinstance(value, str):
        return ""
    return html.unescape(re.sub(r"<[^>]*>", " ", value)).strip()


def canonical_uri(uri, release):
    if not isinstance(uri, str) or not uri.strip():
        raise ValueError("WHO returned an empty entity URI.")

    parsed = urlparse(uri.strip())
    if parsed.hostname != "id.who.int":
        raise ValueError(f"Unexpected WHO entity host: {parsed.hostname!r}")

    path = parsed.path.rstrip("/")
    expected = f"/icd/release/11/{release}/mms/"

    if not path.startswith(expected):
        raise ValueError(f"Entity URI is outside configured release: {uri}")

    if parsed.query or parsed.fragment:
        raise ValueError(f"Unexpected query or fragment in entity URI: {uri}")

    return f"https://id.who.int{path}"


def fetch_entity(uri, headers):
    last_error = None

    for attempt in range(4):
        try:
            response = requests.get(
                uri,
                headers=headers,
                timeout=(5, 15),
            )

            if response.status_code == 429 or response.status_code >= 500:
                if attempt < 3:
                    time.sleep(min(2 ** attempt, 8))
                    continue

            response.raise_for_status()
            payload = response.json()

            if not isinstance(payload, dict):
                raise ValueError(f"WHO returned a non-object entity: {uri}")

            return payload

        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            if attempt < 3:
                time.sleep(min(2 ** attempt, 8))

    raise RuntimeError(f"Failed to fetch {uri}: {last_error}")


def extract_terms(payload):
    raw_terms = payload.get("indexTerm") or []

    if not isinstance(raw_terms, list):
        raise ValueError("WHO indexTerm field is not a list.")

    terms = []
    seen = set()

    for item in raw_terms:
        if isinstance(item, dict):
            term = label_value(item.get("label", ""))
        else:
            term = label_value(item)

        if term:
            key = term.casefold()
            if key not in seen:
                seen.add(key)
                terms.append(term)

    return terms


class Command(BaseCommand):
    help = (
        "Build the local ICD-11 MMS catalogue from the configured WHO release. "
        "Dry-run by default; use --commit to write."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--commit",
            action="store_true",
            help="Publish the fully validated catalogue to the database.",
        )
        parser.add_argument(
            "--replace-existing",
            action="store_true",
            help="Replace this release's existing catalogue during commit.",
        )

    def handle(self, *args, **options):
        release = settings.WHO_ICD_RELEASE
        language = settings.WHO_ICD_LANGUAGE or "en"

        if not release:
            raise CommandError("WHO_ICD_RELEASE is not configured.")

        if language.lower() != "en":
            raise CommandError(
                "This importer currently supports English only. "
                "Set WHO_ICD_LANGUAGE=en."
            )

        if options["replace_existing"] and not options["commit"]:
            raise CommandError(
                "--replace-existing requires --commit."
            )

        database_name = str(settings.DATABASES["default"]["NAME"])
        existing_count = ICD11CatalogueEntry.objects.filter(
            release=release
        ).count()

        if options["commit"]:
            if not database_name.lower().startswith("test_"):
                raise CommandError(
                    "Safety stop: --commit is allowed only on a test_ database. "
                    f"Current database name: {database_name}"
                )

            if existing_count and not options["replace_existing"]:
                raise CommandError(
                    f"{existing_count} entries already exist for {release}. "
                    "Use --replace-existing only after reviewing the dry-run."
                )

        self.stdout.write(f"WHO release: {release}")
        self.stdout.write(f"Language: {language}")
        self.stdout.write(f"Database: {database_name}")
        self.stdout.write(f"Existing entries for release: {existing_count}")
        self.stdout.write("Starting read-only WHO hierarchy crawl...")

        token = _get_access_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "API-Version": "v2",
            "Accept": "application/json",
            "Accept-Language": language,
        }

        root_uri = (
            f"https://id.who.int/icd/release/11/{release}/mms"
        )
        root = fetch_entity(root_uri, headers)

        if root.get("releaseId") != release:
            raise CommandError(
                "WHO root release does not match configured release."
            )

        root_children = root.get("child")
        if not isinstance(root_children, list) or not root_children:
            raise CommandError("WHO root has no valid chapter references.")

        checkpoint_dir = (
            Path(settings.BASE_DIR) / "data" / "icd11" / "checkpoints"
        )
        checkpoint_dir.mkdir(parents=True, exist_ok=True)
        checkpoint_path = checkpoint_dir / f"mms_{release}.json"

        visited = {}
        if checkpoint_path.exists():
            try:
                checkpoint = json.loads(
                    checkpoint_path.read_text(encoding="utf-8")
                )
                if (
                    checkpoint.get("release") != release
                    or checkpoint.get("root_uri") != root_uri
                    or not isinstance(checkpoint.get("visited"), dict)
                ):
                    raise ValueError("Checkpoint release or structure mismatch.")
                visited = checkpoint["visited"]
                self.stdout.write(
                    f"Resuming checkpoint: {len(visited)} entities already fetched."
                )
            except Exception as exc:
                raise CommandError(
                    f"Checkpoint is invalid; preserve it and inspect it: {exc}"
                ) from exc

        def save_checkpoint():
            payload = {
                "release": release,
                "root_uri": root_uri,
                "visited": visited,
            }
            temporary_path = checkpoint_path.with_suffix(".json.tmp")
            temporary_path.write_text(
                json.dumps(payload, ensure_ascii=False),
                encoding="utf-8",
            )
            temporary_path.replace(checkpoint_path)

        # Rebuild the traversal queue from the root and saved responses.
        queue = deque()
        queued = set()

        for child in root_children:
            uri = canonical_uri(child, release)
            if uri not in queued:
                queue.append((uri, 1))
                queued.add(uri)

        processed = 0
        while queue:
            uri, depth = queue.popleft()

            if depth > MAX_DEPTH:
                raise CommandError(
                    f"Hierarchy exceeded maximum depth at {uri}."
                )

            if uri not in visited:
                try:
                    visited[uri] = fetch_entity(uri, headers)
                    save_checkpoint()
                except Exception as exc:
                    raise CommandError(
                        f"WHO fetch failed at {uri}. "
                        f"Checkpoint preserved at {checkpoint_path}. "
                        f"Rerun the command to resume. Details: {exc}"
                    ) from exc

                processed += 1
                if processed == 1 or processed % 25 == 0:
                    self.stdout.write(
                        f"Fetched {len(visited)} entities "
                        f"(this run: {processed})."
                    )

            payload = visited[uri]
            children = payload.get("child") or []
            if not isinstance(children, list):
                raise CommandError(
                    f"Invalid child list returned for {uri}."
                )

            for child in children:
                child_uri = canonical_uri(child, release)
                if child_uri not in queued:
                    queue.append((child_uri, depth + 1))
                    queued.add(child_uri)

            if len(visited) > MAX_ENTITIES:
                raise CommandError(
                    "Hierarchy exceeded safety limit for entity count."
                )

        category_records = {}
        category_children = {}
        class_counts = {}
        total_references = 0

        for uri, payload in visited.items():
            kind = str(payload.get("classKind") or "").lower()
            class_counts[kind or "root_or_unspecified"] = (
                class_counts.get(kind or "root_or_unspecified", 0) + 1
            )

            children = payload.get("child") or []
            child_uris = [
                canonical_uri(child, release) for child in children
            ]
            total_references += len(child_uris)

            if kind == "category":
                code = str(payload.get("code") or "").strip()
                title = label_value(payload.get("title"))
                terms = extract_terms(payload)

                if not code or not title:
                    raise CommandError(
                        f"Coded category is missing code or title: {uri}"
                    )

                if len(code) > 20 or len(title) > 255:
                    raise CommandError(
                        f"Category exceeds local field limits: {code}"
                    )

                if uri in category_records:
                    raise CommandError(f"Duplicate category URI: {uri}")

                category_records[uri] = {
                    "release": release,
                    "code": code,
                    "title": title,
                    "uri": uri,
                    "class_kind": "category",
                    "index_terms": terms,
                    "search_text": " ".join([title] + terms),
                }
                category_children[uri] = child_uris

        self.stdout.write(
            f"Hierarchy crawl complete: {len(visited)} entities; "
            f"{len(category_records)} coded categories."
        )

        if not category_records:
            raise CommandError("No coded ICD-11 categories were discovered.")

        code_to_uri = {}
        for uri, record in category_records.items():
            code = record["code"]
            if code in code_to_uri:
                raise CommandError(
                    f"Duplicate ICD-11 code {code}: "
                    f"{code_to_uri[code]} and {uri}"
                )
            code_to_uri[code] = uri

        for uri, record in category_records.items():
            is_leaf = True

            for child_uri in category_children[uri]:
                child_payload = visited.get(child_uri)
                if child_payload is None:
                    raise CommandError(
                        f"Missing fetched child entity: {child_uri}"
                    )

                if str(child_payload.get("classKind") or "").lower() == "category":
                    is_leaf = False
                    break

            record["is_leaf"] = is_leaf

        entries = [
            ICD11CatalogueEntry(**record)
            for record in category_records.values()
        ]
        entries.sort(key=lambda entry: entry.code)

        leaf_count = sum(1 for entry in entries if entry.is_leaf)
        parent_count = len(entries) - leaf_count
        term_count = sum(len(entry.index_terms) for entry in entries)

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("WHO hierarchy validation passed."))
        self.stdout.write(f"Hierarchy entities fetched: {len(visited)}")
        self.stdout.write(f"Child references traversed: {total_references}")
        self.stdout.write(f"Class kinds: {class_counts}")
        self.stdout.write(f"Coded categories: {len(entries)}")
        self.stdout.write(f"Leaf categories: {leaf_count}")
        self.stdout.write(f"Parent categories: {parent_count}")
        self.stdout.write(f"Index terms: {term_count}")
        self.stdout.write("Sample entries:")

        for entry in entries[:10]:
            self.stdout.write(
                f"  {entry.code} | {entry.title} | "
                f"leaf={entry.is_leaf} | terms={len(entry.index_terms)}"
            )

        if not options["commit"]:
            self.stdout.write("")
            self.stdout.write(
                self.style.WARNING(
                    "DRY-RUN ONLY: no database records were written. "
                    "Review the counts before using --commit."
                )
            )
            return

        if existing_count and not options["replace_existing"]:
            raise CommandError(
                "Catalogue changed during validation or already exists. "
                "Refusing to publish."
            )

        with transaction.atomic():
            if options["replace_existing"]:
                ICD11CatalogueEntry.objects.filter(
                    release=release
                ).delete()

            ICD11CatalogueEntry.objects.bulk_create(
                entries,
                batch_size=BATCH_SIZE,
            )

            saved_count = ICD11CatalogueEntry.objects.filter(
                release=release
            ).count()

            if saved_count != len(entries):
                raise CommandError(
                    f"Post-write count mismatch: expected {len(entries)}, "
                    f"found {saved_count}. Transaction will roll back."
                )

        self.stdout.write("")
        self.stdout.write(
            self.style.SUCCESS(
                f"Published {len(entries)} ICD-11 MMS entries "
                f"for release {release}."
            )
        )
