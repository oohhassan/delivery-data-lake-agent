"""Fill the lake with the four clean tables and a data dictionary."""

from pathlib import Path

from agent.settings import CLEAN_BUCKET, TABLES

DATA = Path(__file__).parent.parent / "data"


def load_lake(lake):
    if CLEAN_BUCKET not in lake.list_buckets():
        lake.create_bucket(CLEAN_BUCKET)
    already_there = [name for name, _ in lake.list_files(CLEAN_BUCKET)]
    for table in TABLES:
        path = f"{table}/{table}.parquet"
        if path not in already_there:
            lake.put_file(CLEAN_BUCKET, path, (DATA / f"{table}.parquet").read_bytes(), _setup=True)
    # Always refreshed, so edits to the dictionary reach the agent.
    lake.put_file(CLEAN_BUCKET, "data_dictionary.md", (DATA / "data_dictionary.md").read_text(), _setup=True)


if __name__ == "__main__":
    from agent.lake import Lake

    lake = Lake()
    load_lake(lake)
    for name, size in lake.list_files(CLEAN_BUCKET):
        print(f"{size:>10,}  {CLEAN_BUCKET}/{name}")
