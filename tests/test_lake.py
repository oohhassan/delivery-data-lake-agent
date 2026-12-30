"""The lake's own rules, which hold no matter what the AI asks for."""

import pytest

from agent.lake import LakeError
from agent.settings import CLEAN_BUCKET


def test_create_save_list_and_delete(lake):
    lake.create_bucket("reports")
    lake.put_file("reports", "a.txt", "hello")
    assert lake.list_files("reports") == [("a.txt", 5)]
    assert lake.read_file("reports", "a.txt") == b"hello"
    lake.delete_file("reports", "a.txt")
    lake.delete_bucket("reports")
    assert lake.list_buckets() == [CLEAN_BUCKET]


def test_source_tables_cannot_be_changed(lake):
    with pytest.raises(LakeError, match="can't change"):
        lake.delete_file(CLEAN_BUCKET, "orders/orders.parquet")
    with pytest.raises(LakeError, match="can't change"):
        lake.put_file(CLEAN_BUCKET, "extra.txt", "x")
    with pytest.raises(LakeError, match="can't change"):
        lake.delete_bucket(CLEAN_BUCKET)


def test_files_are_never_overwritten(lake):
    lake.create_bucket("reports")
    lake.put_file("reports", "a.txt", "first")
    with pytest.raises(LakeError, match="already exists"):
        lake.put_file("reports", "a.txt", "second")
    assert lake.read_file("reports", "a.txt") == b"first"


def test_other_buckets_are_out_of_reach(lake):
    lake.s3.create_bucket(Bucket="someone-elses-bucket")
    assert "someone-elses-bucket" not in lake.list_buckets()
    with pytest.raises(LakeError):
        lake.list_files("someone-elses-bucket")
    with pytest.raises(LakeError):
        lake.delete_bucket("someone-elses-bucket")


def test_full_bucket_cannot_be_deleted(lake):
    lake.create_bucket("reports")
    lake.put_file("reports", "a.txt", "x")
    with pytest.raises(LakeError, match="still has files"):
        lake.delete_bucket("reports")
