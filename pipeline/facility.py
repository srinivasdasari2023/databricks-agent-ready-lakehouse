"""The lakehouse as a Spark Declarative Pipeline.

The same file runs on Databricks (Lakeflow) and on open-source Spark. Only the file reader differs.
"""

from functools import reduce

from pyspark import pipelines as dp
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from facility_lakehouse import contracts
from facility_lakehouse.semantics import product_schema, products
from facility_lakehouse.transform.comfort import zone_hours
from facility_lakehouse.transform.notes import searchable_notes
from facility_lakehouse.transform.work_orders import rate_work_orders

spark = SparkSession.active()
LANDING = spark.conf.get("facility.landing")
READER = spark.conf.get("facility.reader", "cloudFiles")


def silver(dataset: str) -> DataFrame:
    return spark.read.table(f"silver.{dataset}")


def ingest(dataset: str) -> None:
    contract = contracts.load(dataset)

    @dp.table(
        name=f"bronze.{dataset}",
        comment=f"Raw lines from: {contract.source}. Kept exactly as delivered.",
    )
    def bronze() -> DataFrame:
        stream = spark.readStream.format(READER)
        if READER == "cloudFiles":
            stream = stream.option("cloudFiles.format", "text")
        return (
            stream.schema("value STRING")
            .load(f"{LANDING}/{dataset}")
            .select(
                F.col("value").alias("_line"),
                F.col("_metadata.file_path").alias("_file"),
                F.current_timestamp().alias("_ingested_at"),
            )
        )

    @dp.materialized_view(name=f"silver.{dataset}", comment=contract.description)
    def accepted() -> DataFrame:
        return contracts.accept(spark.read.table(f"bronze.{dataset}"), contract)


for name in contracts.DATASETS:
    ingest(name)


def for_each_dataset(build) -> DataFrame:
    parts = [
        build(spark.read.table(f"bronze.{name}"), contracts.load(name))
        for name in contracts.DATASETS
    ]
    return reduce(DataFrame.unionByName, parts)


@dp.materialized_view(
    name="ops.quarantine",
    comment="Records that broke a data contract, with the reasons and the original line.",
)
def quarantine() -> DataFrame:
    return for_each_dataset(contracts.reject)


@dp.materialized_view(
    name="ops.data_quality",
    comment="For each source: records received, accepted, repeated and rejected.",
)
def data_quality() -> DataFrame:
    return for_each_dataset(contracts.quality)


def product(name: str) -> dict:
    return {
        "name": name,
        "comment": products()[name]["description"],
        "schema": product_schema(name),
    }


@dp.materialized_view(**product("gold.dim_site"))
def dim_site() -> DataFrame:
    return silver("sites").select(*products()["gold.dim_site"]["columns"])


@dp.materialized_view(**product("gold.fact_work_order"))
def fact_work_order() -> DataFrame:
    rated = rate_work_orders(
        silver("work_order_events"), silver("sites"), silver("holidays"), silver("sla_terms")
    )
    return rated.select(*products()["gold.fact_work_order"]["columns"])


@dp.materialized_view(**product("gold.fact_zone_hour"))
def fact_zone_hour() -> DataFrame:
    hours = zone_hours(
        silver("zone_readings"), silver("zones"), silver("sites"), silver("holidays")
    )
    return hours.select(*products()["gold.fact_zone_hour"]["columns"])


@dp.materialized_view(
    name="retrieval.searchable_notes",
    comment="Technician notes without known personal data. Staging for the per-client indexes.",
)
def notes() -> DataFrame:
    return searchable_notes(
        silver("technician_notes"), spark.read.table("gold.fact_work_order"), silver("sites")
    )
