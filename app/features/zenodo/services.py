import logging
import os
from html import escape
from io import BytesIO

import requests
from dotenv import load_dotenv
from flask import Response, jsonify
from flask_login import current_user
from splent_framework.services.BaseService import BaseService

from app.features.dataset.models import BaseDataset, BaseDatasetItem
from app.features.zenodo.repositories import ZenodoRepository
from app.features.zenodo.urls import get_zenodo_api_url
from app.storage import dataset_folder

logger = logging.getLogger(__name__)

load_dotenv()


class ZenodoMetadataError(Exception):
    """The published deposition could not be updated."""


def _identifier_key(value: str) -> str:
    value = value.strip().casefold()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/"):
        if value.startswith(prefix):
            return value.removeprefix(prefix)
    return value


class ZenodoService(BaseService):

    def get_zenodo_url(self):

        return get_zenodo_api_url()

    def get_zenodo_access_token(self):
        return os.getenv("ZENODO_ACCESS_TOKEN")

    def __init__(self):
        super().__init__(ZenodoRepository())
        self.ZENODO_ACCESS_TOKEN = self.get_zenodo_access_token()
        self.ZENODO_API_URL = self.get_zenodo_url()
        self.headers = {"Content-Type": "application/json"}
        self.params = {"access_token": self.ZENODO_ACCESS_TOKEN}

    def test_connection(self) -> bool:
        """
        Test the connection with Zenodo.

        Returns:
            bool: True if the connection is successful, False otherwise.
        """
        response = requests.get(self.ZENODO_API_URL, params=self.params, headers=self.headers)
        return response.status_code == 200

    def test_full_connection(self) -> Response:
        """
        Test the connection with Zenodo by creating a deposition,
        uploading a test file, and deleting the deposition.
        """
        success = True
        messages = []

        # Step 1: Create a deposition on Zenodo
        data = {
            "metadata": {
                "title": "Test Deposition",
                "upload_type": "dataset",
                "description": "This is a test deposition created via Zenodo API",
                "creators": [{"name": "John Doe"}],
            }
        }

        response = requests.post(
            self.ZENODO_API_URL,
            json=data,
            params=self.params,
            headers=self.headers,
        )

        if response.status_code != 201:
            return jsonify(
                {
                    "success": False,
                    "messages": [f"Failed to create test deposition on Zenodo. Response code: {response.status_code}"],
                }
            )

        deposition_id = response.json()["id"]

        # Step 2: Upload a test file from memory
        data = {"name": "test_file.txt"}
        publish_url = f"{self.ZENODO_API_URL}/{deposition_id}/files"

        with BytesIO(b"This is a test file with some content.") as file:
            response = requests.post(
                publish_url,
                params=self.params,
                data=data,
                files={"file": ("test_file.txt", file)},
            )

        logger.info(f"Publish URL: {publish_url}")
        logger.info(f"Response Status Code: {response.status_code}")
        logger.info(f"Response Content: {response.content}")

        if response.status_code != 201:
            messages.append(f"Failed to upload test file to Zenodo. Response code: {response.status_code}")
            success = False

        # Step 3: Delete the deposition
        response = requests.delete(
            f"{self.ZENODO_API_URL}/{deposition_id}",
            params=self.params,
        )

        if response.status_code != 204:
            messages.append(f"Failed to delete test deposition on Zenodo. Response code: {response.status_code}")
            success = False

        return jsonify({"success": success, "messages": messages})

    def get_all_depositions(self) -> dict:
        """
        Get all depositions from Zenodo.

        Returns:
            dict: The response in JSON format with the depositions.
        """
        response = requests.get(self.ZENODO_API_URL, params=self.params, headers=self.headers)
        if response.status_code != 200:
            raise Exception("Failed to get depositions")
        return response.json()

    def create_new_deposition(self, dataset: BaseDataset) -> dict:
        """
        Create a new deposition in Zenodo.

        Args:
            dataset (BaseDataset): The dataset containing the metadata of the deposition.

        Returns:
            dict: The response in JSON format with the details of the created deposition.
        """

        logger.info("Dataset sending to Zenodo...")
        logger.info(f"Publication type...{dataset.ds_meta_data.publication_type.value}")

        publication_type = dataset.ds_meta_data.publication_type.value
        metadata = {
            "title": dataset.ds_meta_data.title,
            "upload_type": "dataset" if publication_type == "none" else "publication",
            **({"publication_type": publication_type} if publication_type != "none" else {}),
            "description": dataset.ds_meta_data.description,
            "creators": [
                {
                    "name": author.name,
                    **({"affiliation": author.affiliation} if author.affiliation else {}),
                    **({"orcid": author.orcid} if author.orcid else {}),
                }
                for author in dataset.ds_meta_data.authors
            ],
            "keywords": (
                ["uvlhub"] if not dataset.ds_meta_data.tags else dataset.ds_meta_data.tags.split(", ") + ["uvlhub"]
            )
            + ([] if dataset.type == "uvl" else [dataset.type]),
            "access_right": "open",
            "license": "CC-BY-4.0",
        }

        data = {"metadata": metadata}

        response = requests.post(self.ZENODO_API_URL, params=self.params, json=data, headers=self.headers)
        if response.status_code != 201:
            error_message = f"Failed to create deposition. Error details: {response.json()}"
            raise Exception(error_message)
        return response.json()

    def edit_published_metadata(self, dataset: BaseDataset, changes: dict) -> None:
        metadata = dataset.ds_meta_data
        url = f"{self.ZENODO_API_URL.rstrip('/')}/{metadata.deposition_id}"
        options = {"params": self.params, "headers": self.headers, "timeout": 10}
        opened_edit = False
        try:
            response = requests.get(url, **options)
            response.raise_for_status()
            deposition = response.json()
            if deposition["state"] != "inprogress":
                if deposition.get("doi") != metadata.dataset_doi:
                    raise ZenodoMetadataError("The deposition DOI does not match the dataset")
                response = requests.post(f"{url}/actions/edit", **options)
                response.raise_for_status()
                opened_edit = True
                deposition = response.json()
            else:
                remote_doi = deposition.get("doi") or deposition["metadata"].get("doi")
                if remote_doi != metadata.dataset_doi:
                    raise ZenodoMetadataError("The open edit could not be matched to the dataset DOI")

            editable = deposition["metadata"]
            editable.pop("prereserve_doi", None)
            editable["version"] = dataset.version
            if "title" in changes:
                editable["title"] = metadata.title
            if "description" in changes:
                editable["description"] = escape(metadata.description)
            if "authors" in changes:
                editable["creators"] = [
                    {field: value for field, value in author.to_dict().items() if value} for author in metadata.authors
                ]
            if "tags" in changes:
                tags = [tag.strip() for tag in (metadata.tags or "").split(",") if tag.strip()]
                editable["keywords"] = list(
                    dict.fromkeys(tags + ["uvlhub"] + ([] if dataset.type == "uvl" else [dataset.type]))
                )
            if "publication_type" in changes:
                publication_type = metadata.publication_type.value
                if publication_type == "none":
                    editable["upload_type"] = "dataset"
                    editable.pop("publication_type", None)
                else:
                    editable.update(upload_type="publication", publication_type=publication_type)
            if "publication_doi" in changes:
                previous = changes["publication_doi"]["old"]
                identifiers = {_identifier_key(value) for value in (previous, metadata.publication_doi) if value}
                related = [
                    entry
                    for entry in editable.get("related_identifiers", [])
                    if entry["relation"] != "isSupplementTo" or _identifier_key(entry["identifier"]) not in identifiers
                ]
                if metadata.publication_doi:
                    related.append({"identifier": metadata.publication_doi, "relation": "isSupplementTo"})
                editable["related_identifiers"] = related

            response = requests.put(url, json={"metadata": editable}, **options)
            response.raise_for_status()
            response = requests.post(f"{url}/actions/publish", **options)
            response.raise_for_status()
            if response.json().get("doi") != metadata.dataset_doi:
                raise ZenodoMetadataError("The DOI returned after publishing does not match the dataset")
        except (requests.RequestException, KeyError, TypeError, ValueError) as error:
            if opened_edit:
                # The remote record may already be published if the response was lost.
                # Zenodo accepts discard only while a metadata draft is open.
                try:
                    discarded = requests.post(f"{url}/actions/discard", **options)
                    discarded.raise_for_status()
                except requests.RequestException:
                    logger.warning("Zenodo did not confirm discard for deposition %s", metadata.deposition_id)
            raise ZenodoMetadataError("Zenodo could not confirm the metadata update") from error

    def upload_file(self, dataset: BaseDataset, deposition_id: int, item: BaseDatasetItem, user=None) -> dict:
        """
        Upload a file to a deposition in Zenodo.

        Args:
            deposition_id (int): The ID of the deposition in Zenodo.
            item (BaseDatasetItem): The dataset item whose file is uploaded.
            user (User): The User object representing the file owner.

        Returns:
            dict: The response in JSON format with the details of the uploaded file.
        """
        filename = item.item_meta_data.filename
        data = {"name": filename}
        user_id = current_user.id if user is None else user.id
        file_path = os.path.join(
            dataset_folder(user_id, dataset.id),
            filename,
        )

        publish_url = f"{self.ZENODO_API_URL}/{deposition_id}/files"
        with open(file_path, "rb") as file:
            response = requests.post(publish_url, params=self.params, data=data, files={"file": file})
        if response.status_code != 201:
            error_message = f"Failed to upload files. Error details: {response.json()}"
            raise Exception(error_message)
        return response.json()

    def publish_deposition(self, deposition_id: int) -> dict:
        """
        Publish a deposition in Zenodo.

        Args:
            deposition_id (int): The ID of the deposition in Zenodo.

        Returns:
            dict: The response in JSON format with the details of the published deposition.
        """
        publish_url = f"{self.ZENODO_API_URL}/{deposition_id}/actions/publish"
        response = requests.post(publish_url, params=self.params, headers=self.headers)
        if response.status_code != 202:
            raise Exception("Failed to publish deposition")
        return response.json()

    def get_deposition(self, deposition_id: int) -> dict:
        """
        Get a deposition from Zenodo.

        Args:
            deposition_id (int): The ID of the deposition in Zenodo.

        Returns:
            dict: The response in JSON format with the details of the deposition.
        """
        deposition_url = f"{self.ZENODO_API_URL}/{deposition_id}"
        response = requests.get(deposition_url, params=self.params, headers=self.headers)
        if response.status_code != 200:
            raise Exception("Failed to get deposition")
        return response.json()

    def get_doi(self, deposition_id: int) -> str:
        """
        Get the DOI of a deposition from Zenodo.

        Args:
            deposition_id (int): The ID of the deposition in Zenodo.

        Returns:
            str: The DOI of the deposition.
        """
        return self.get_deposition(deposition_id).get("doi")
