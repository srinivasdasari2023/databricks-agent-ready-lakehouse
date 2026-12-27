"""Publishes notes to one table per client, touching only the notes that changed.

A search index ignores the row policies of its source table, so each client gets a separate
table and index, and access is granted per index. Rewriting only changed notes matters because
every rewritten row is masked and embedded again, and both are billed.
"""

from __future__ import annotations

from pyspark.sql import SparkSession

from facility_lakehouse.semantics import access


def table_name(client: str) -> str:
    return f"notes_{client}"


def publish(spark: SparkSession, schema: str, mask_people: bool) -> dict[str, int]:
    """Bring every client table up to date. Returns the number of rows written or deleted.

    ``mask_people`` removes the names that no roster contains, with the Databricks function
    ``ai_mask``. It does not exist in open-source Spark.
    """
    staged = f"{schema}.searchable_notes"
    changes = {}
    for client in access()["clients"]:
        target = f"{schema}.{table_name(client)}"
        spark.sql(
            f"CREATE TABLE IF NOT EXISTS {target} USING delta "
            "TBLPROPERTIES (delta.enableChangeDataFeed = true) "
            f"AS SELECT * FROM {staged} WHERE false"
        )
        mine = f"SELECT * FROM {staged} WHERE client_id = '{client}'"
        text = "ai_mask(s.content, array('person'))" if mask_people else "s.content"
        # content_hash describes the text before masking, so unchanged notes are never masked again.
        changed = (
            f"SELECT s.* EXCEPT (content, content_hash), {text} AS content, s.content_hash "
            f"FROM ({mine}) AS s LEFT ANTI JOIN {target} AS t "
            "ON s.note_id = t.note_id AND s.content_hash = t.content_hash "
            "AND s.restore_outcome = t.restore_outcome"
        )
        merged = spark.sql(
            f"MERGE INTO {target} AS t USING ({changed}) AS s ON t.note_id = s.note_id "
            "WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *"
        ).first()
        gone = f"SELECT t.note_id FROM {target} AS t LEFT ANTI JOIN ({mine}) AS m USING (note_id)"
        deleted = spark.sql(
            f"MERGE INTO {target} AS t USING ({gone}) AS s ON t.note_id = s.note_id "
            "WHEN MATCHED THEN DELETE"
        ).first()
        changes[client] = merged["num_affected_rows"] + deleted["num_affected_rows"]
    return changes


def sync_indexes(client, catalog: str, changes: dict[str, int]) -> list[str]:
    """Refresh the indexes of clients whose notes changed. ``client`` is a WorkspaceClient."""
    existing = {
        index.name
        for endpoint in client.vector_search_endpoints.list_endpoints()
        for index in client.vector_search_indexes.list_indexes(endpoint.name)
    }
    names = [f"{catalog}.retrieval.{table_name(c)}_index" for c, n in changes.items() if n]
    synced = [name for name in names if name in existing]
    for name in synced:
        client.vector_search_indexes.sync_index(name)
    return synced
