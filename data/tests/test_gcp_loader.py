import os
import tempfile
import unittest

from crawler.gcp_loader import GcpConfig, _sanitize_table_name, upload_run_outputs


class _FakeLogger:
    def info(self, *args, **kwargs):
        return None

    def warning(self, *args, **kwargs):
        return None


class _FakeBlob:
    def __init__(self, name: str, uploaded: list[tuple[str, str]], fail_once_names: set[str]) -> None:
        self.name = name
        self._uploaded = uploaded
        self._fail_once_names = fail_once_names

    def upload_from_filename(self, filename: str) -> None:
        if self.name in self._fail_once_names:
            self._fail_once_names.remove(self.name)
            raise RuntimeError(
                "403: service-account does not have storage.objects.delete access to the Google Cloud Storage object"
            )
        self._uploaded.append((self.name, filename))


class _FakeBucket:
    def __init__(self, uploaded: list[tuple[str, str]], fail_once_names: set[str]) -> None:
        self._uploaded = uploaded
        self._fail_once_names = fail_once_names

    def blob(self, name: str) -> _FakeBlob:
        return _FakeBlob(name=name, uploaded=self._uploaded, fail_once_names=self._fail_once_names)


class _FakeStorageClient:
    def __init__(self, fail_once_names: set[str] | None = None) -> None:
        self.uploaded: list[tuple[str, str]] = []
        self.bucket_name: str | None = None
        self.fail_once_names: set[str] = set(fail_once_names or set())

    def bucket(self, name: str) -> _FakeBucket:
        self.bucket_name = name
        return _FakeBucket(uploaded=self.uploaded, fail_once_names=self.fail_once_names)


class GcpLoaderTests(unittest.TestCase):
    def test_sanitize_table_name(self) -> None:
        self.assertEqual(_sanitize_table_name("raw-naver.place"), "raw_naver_place")
        self.assertEqual(_sanitize_table_name("123"), "t_123")

    def test_upload_to_gcs_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = os.path.join(td, "raw", "naver_place", "part=0", "dt=20260227")
            os.makedirs(base, exist_ok=True)
            file_path = os.path.join(base, "place.jsonl")
            with open(file_path, "w", encoding="utf-8") as f:
                f.write('{"name":"x"}\n')

            config = GcpConfig(
                enabled=True,
                project_id="demo-project",
                gcs_bucket="demo-bucket",
                bq_dataset=None,
                location="US",
                gcs_prefix="bakery-crawler",
                table_prefix="raw",
            )
            fake_storage = _FakeStorageClient()
            out = upload_run_outputs(
                config=config,
                source="naver_place",
                part=0,
                dt="20260227",
                data_root=td,
                logger=_FakeLogger(),
                storage_client=fake_storage,
                bigquery_client=None,
            )

            self.assertEqual(fake_storage.bucket_name, "demo-bucket")
            self.assertEqual(len(fake_storage.uploaded), 1)
            self.assertEqual(len(out), 1)
            self.assertTrue(out[0]["gcs_uri"].startswith("gs://demo-bucket/bakery-crawler/raw/naver_place/"))

    def test_upload_retries_with_new_object_name_on_delete_permission_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = os.path.join(td, "raw", "naver_place", "part=0", "dt=20260227")
            os.makedirs(base, exist_ok=True)
            file_path = os.path.join(base, "place.jsonl")
            with open(file_path, "w", encoding="utf-8") as f:
                f.write('{"name":"x"}\n')

            config = GcpConfig(
                enabled=True,
                project_id="demo-project",
                gcs_bucket="demo-bucket",
                bq_dataset=None,
                location="US",
                gcs_prefix="bakery-crawler",
                table_prefix="raw",
            )
            initial_object = "bakery-crawler/raw/naver_place/part=0/dt=20260227/place.jsonl"
            fake_storage = _FakeStorageClient(fail_once_names={initial_object})

            out = upload_run_outputs(
                config=config,
                source="naver_place",
                part=0,
                dt="20260227",
                data_root=td,
                logger=_FakeLogger(),
                storage_client=fake_storage,
                bigquery_client=None,
            )

            self.assertEqual(len(fake_storage.uploaded), 1)
            uploaded_object_name = fake_storage.uploaded[0][0]
            self.assertIn("place__run=", uploaded_object_name)
            self.assertTrue(uploaded_object_name.endswith(".jsonl"))
            self.assertEqual(len(out), 1)
            self.assertIn("place__run=", out[0]["gcs_uri"])

    def test_validate_missing_required_env(self) -> None:
        config = GcpConfig(
            enabled=True,
            project_id="",
            gcs_bucket="",
            bq_dataset=None,
            location="US",
            gcs_prefix="bakery-crawler",
            table_prefix="raw",
        )
        with self.assertRaises(ValueError):
            config.validate()


if __name__ == "__main__":
    unittest.main()
