import os
import shutil
from datetime import datetime, timezone

from dotenv import load_dotenv
from splent_framework.seeders.BaseSeeder import BaseSeeder

from app.features.auth.models import User
from app.features.dataset.models import (
    Author,
    DSMetaData,
    DSMetrics,
    ItemMetaData,
    MusicXMLDataset,
    MusicXMLScore,
    PublicationType,
    UVLDataset,
    UVLModel,
)
from app.features.hubfile.models import Hubfile
from app.features.musicxml.services import extract_musicxml_metadata


class DataSetSeeder(BaseSeeder):

    priority = 2  # Lower priority

    def run(self):
        # Retrieve users
        user1 = User.query.filter_by(email="user1@example.com").first()
        user2 = User.query.filter_by(email="user2@example.com").first()

        if not user1 or not user2:
            raise Exception("Users not found. Please seed users first.")

        # Each seeded UVL dataset receives three feature models below, so the
        # metrics have to describe that same dataset.
        ds_metrics = DSMetrics(number_of_models="3", number_of_features="50")
        seeded_ds_metrics = self.seed([ds_metrics])[0]

        # Create DSMetaData instances
        ds_meta_data_list = [
            DSMetaData(
                deposition_id=1 + i,
                title=f"Sample dataset {i+1}",
                description=f"Description for dataset {i+1}",
                publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
                publication_doi=f"10.1234/dataset{i+1}",
                dataset_doi=f"10.1234/dataset{i+1}",
                tags="tag1, tag2",
                ds_metrics_id=seeded_ds_metrics.id,
            )
            for i in range(4)
        ]
        seeded_ds_meta_data = self.seed(ds_meta_data_list)

        # Create Author instances and associate with DSMetaData
        authors = [
            Author(
                name=f"Author {i+1}",
                affiliation=f"Affiliation {i+1}",
                orcid=f"0000-0000-0000-000{i}",
                ds_meta_data_id=seeded_ds_meta_data[i % 4].id,
            )
            for i in range(4)
        ]
        self.seed(authors)

        # Create UVL dataset instances
        datasets = [
            UVLDataset(
                user_id=user1.id if i % 2 == 0 else user2.id,
                ds_meta_data_id=seeded_ds_meta_data[i].id,
                created_at=datetime.now(timezone.utc),
            )
            for i in range(4)
        ]
        seeded_datasets = self.seed(datasets)

        # Assume there are 12 UVL files, create corresponding metadata and items
        item_meta_data_list = [
            ItemMetaData(
                filename=f"file{i+1}.uvl",
                title=f"Feature Model {i+1}",
                description=f"Description for feature model {i+1}",
                publication_type=PublicationType.SOFTWARE_DOCUMENTATION,
                publication_doi=f"10.1234/fm{i+1}",
                tags="tag1, tag2",
                uvl_version="1.0",
            )
            for i in range(12)
        ]
        seeded_item_meta_data = self.seed(item_meta_data_list)

        # Create Author instances and associate with item metadata
        item_authors = [
            Author(
                name=f"Author {i+5}",
                affiliation=f"Affiliation {i+5}",
                orcid=f"0000-0000-0000-000{i+5}",
                item_meta_data_id=seeded_item_meta_data[i].id,
            )
            for i in range(12)
        ]
        self.seed(item_authors)

        items = [
            UVLModel(data_set_id=seeded_datasets[i // 3].id, item_meta_data_id=seeded_item_meta_data[i].id)
            for i in range(12)
        ]
        seeded_items = self.seed(items)

        # Create files, associate them with items and copy files
        load_dotenv()
        working_dir = os.getenv("WORKING_DIR", "")
        src_folder = os.path.join(working_dir, "app", "features", "dataset", "uvl_examples")
        for i in range(12):
            file_name = f"file{i+1}.uvl"
            item = seeded_items[i]
            dataset = next(ds for ds in seeded_datasets if ds.id == item.data_set_id)
            user_id = dataset.user_id

            dest_folder = os.path.join(working_dir, "uploads", f"user_{user_id}", f"dataset_{dataset.id}")
            os.makedirs(dest_folder, exist_ok=True)
            shutil.copy(os.path.join(src_folder, file_name), dest_folder)

            file_path = os.path.join(dest_folder, file_name)

            uvl_file = Hubfile(
                name=file_name,
                checksum=f"checksum{i+1}",
                size=os.path.getsize(file_path),
                item_id=item.id,
            )
            self.seed([uvl_file])

        # One MusicXML dataset with two scores, mirroring the UVL seed data.
        # Scores are not UVL feature models, so they get their own metrics row
        # instead of inheriting the UVL model and feature counts.
        musicxml_metrics = self.seed([DSMetrics(number_of_models="2", number_of_features="0")])[0]
        musicxml_ds_meta = self.seed(
            [
                DSMetaData(
                    deposition_id=100,
                    title="Sample MusicXML dataset",
                    description="Description for the seeded MusicXML dataset",
                    publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
                    publication_doi="10.1234/musicxml",
                    dataset_doi="10.1234/musicxml",
                    tags="musicxml",
                    ds_metrics_id=musicxml_metrics.id,
                )
            ]
        )[0]
        self.seed([Author(name="MusicXML Author", ds_meta_data_id=musicxml_ds_meta.id)])

        musicxml_dataset = self.seed(
            [
                MusicXMLDataset(
                    user_id=user2.id,
                    ds_meta_data_id=musicxml_ds_meta.id,
                    created_at=datetime.now(timezone.utc),
                )
            ]
        )[0]

        examples_dir = os.path.join(os.getenv("WORKING_DIR", ""), "app", "features", "musicxml", "examples")
        for i, file_name in enumerate(("score1.musicxml", "score2.musicxml"), start=1):
            source = os.path.join(examples_dir, file_name)
            extracted = extract_musicxml_metadata(source)
            score_meta = self.seed(
                [
                    ItemMetaData(
                        filename=file_name,
                        title=extracted["title"],
                        description=extracted["description"] or f"MusicXML score {i}",
                        publication_type=PublicationType.SOFTWARE_DOCUMENTATION,
                        publication_doi=f"10.1234/score{i}",
                        tags="musicxml",
                        musicxml_metadata=extracted,
                    )
                ]
            )[0]
            for composer in extracted["composers"]:
                self.seed([Author(name=composer, item_meta_data_id=score_meta.id)])

            score = self.seed([MusicXMLScore(data_set_id=musicxml_dataset.id, item_meta_data_id=score_meta.id)])[0]

            dest_folder = os.path.join(
                os.getenv("WORKING_DIR", ""), "uploads", f"user_{user2.id}", f"dataset_{musicxml_dataset.id}"
            )
            os.makedirs(dest_folder, exist_ok=True)
            shutil.copy(source, dest_folder)
            file_path = os.path.join(dest_folder, file_name)
            self.seed(
                [
                    Hubfile(
                        name=file_name,
                        checksum=f"musicxml-checksum{i}",
                        size=os.path.getsize(file_path),
                        item_id=score.id,
                    )
                ]
            )
