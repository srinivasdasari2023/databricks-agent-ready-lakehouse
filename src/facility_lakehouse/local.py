"""Runs the lakehouse on this machine with open-source Spark and Delta."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

from pyspark import SparkContext
from pyspark.sql import SparkSession

SCHEMAS = ("bronze", "silver", "gold", "semantics", "retrieval", "governance", "ops")
MAVEN = "https://repo1.maven.org/maven2"
DELTA = "4.5.0"
JARS = {
    f"io/delta/delta-spark_4.3_2.13/{DELTA}/delta-spark_4.3_2.13-{DELTA}.jar": "2b764b00df8992ed9443aa7bd2a22c8de3ac09678ffa5b64875fa5f7fbbe8f14",
    f"io/delta/delta-storage/{DELTA}/delta-storage-{DELTA}.jar": "995fb0ddb2b4bcbde287abe5094d75fb460df5b3e343e2a7bb2accd6b838a25e",
    f"io/delta/delta-kernel-api/{DELTA}/delta-kernel-api-{DELTA}.jar": "d691474c217718b14bcfcbd9c9dea93fea5f42dff8b660db9a523dcff5c9488f",
    f"io/delta/delta-kernel-defaults/{DELTA}/delta-kernel-defaults-{DELTA}.jar": "bce0b1bd18f23084608814d0ad899abc1d8665a31e878796d12339a486c05514",
    f"io/delta/delta-kernel-unitycatalog/{DELTA}/delta-kernel-unitycatalog-{DELTA}.jar": "0ac854e2f09da48419b2852c56cd850fa70d8776fd45693b8174a95eb79f8044",
    "io/unitycatalog/unitycatalog-client/0.8.0/unitycatalog-client-0.8.0.jar": "c1a4f5b4446807c11be78f2da6ac73d6592d834d25a07f73643922b9dd027724",
    "io/unitycatalog/unitycatalog-hadoop/0.8.0/unitycatalog-hadoop-0.8.0.jar": "a4d1a4198f81023fd9947e7ed021c75ba6a1145d6829ab03cc1b92eba56ded9d",
}


def _jars() -> list[Path]:
    """Delta for the driver. It must be on the class path before Spark starts."""
    cache = Path(os.environ.get("FACILITY_CACHE", Path.home() / ".cache" / "facility-lakehouse"))
    cache.mkdir(parents=True, exist_ok=True)
    paths = []
    for source, checksum in JARS.items():
        path = cache / source.rsplit("/", 1)[1]
        if not path.exists():
            with urllib.request.urlopen(f"{MAVEN}/{source}") as response:  # noqa: S310
                content = response.read()
            if hashlib.sha256(content).hexdigest() != checksum:
                raise RuntimeError(f"{path.name} does not match its checksum")
            partial = path.with_suffix(f".{os.getpid()}")
            partial.write_bytes(content)
            partial.replace(path)
        paths.append(path)
    return paths


class Workspace:
    """A folder that holds one local lakehouse: landing files, tables and metastore."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.landing = self.root / "landing"

    def reset(self) -> None:
        """Delete the previous run, but only a folder that a previous run created."""
        if self.root.exists():
            if any(self.root.iterdir()) and not (self.root / "conf").exists():
                raise SystemExit(f"{self.root} is not empty and was not created by this tool.")
            shutil.rmtree(self.root)
        self.configure()

    def configure(self) -> None:
        conf = self.root / "conf"
        conf.mkdir(parents=True, exist_ok=True)
        metastore = f"jdbc:derby:;databaseName={self.root}/metastore;create=true"
        settings = {
            "spark.driver.extraClassPath": os.pathsep.join(map(str, _jars())),
            "spark.driver.extraJavaOptions": f"-Dderby.stream.error.file={self.root}/derby.log",
            "spark.driver.memory": "3g",
            "spark.driver.host": "127.0.0.1",
            "spark.driver.bindAddress": "127.0.0.1",
            "spark.log.level": "ERROR",
            "spark.ui.enabled": "false",
            "spark.ui.showConsoleProgress": "false",
            "spark.sql.catalogImplementation": "hive",
            "spark.hadoop.javax.jdo.option.ConnectionURL": metastore,
            "spark.sql.warehouse.dir": f"{self.root}/warehouse",
            "spark.sql.extensions": "io.delta.sql.DeltaSparkSessionExtension",
            "spark.sql.catalog.spark_catalog": "org.apache.spark.sql.delta.catalog.DeltaCatalog",
            "spark.sql.sources.default": "delta",
            "spark.sql.shuffle.partitions": "4",
            "spark.databricks.delta.snapshotPartitions": "2",
            # Databricks sessions run in UTC. Local ones must too, or dates shift.
            "spark.sql.session.timeZone": "UTC",
        }
        text = "".join(f"{key} {value}\n" for key, value in settings.items())
        (conf / "spark-defaults.conf").write_text(text, "utf-8")

    def session(self) -> SparkSession:
        os.environ["SPARK_CONF_DIR"] = str(self.root / "conf")
        spark = SparkSession.builder.master("local[*]").getOrCreate()
        for schema in SCHEMAS:
            spark.sql(f"CREATE DATABASE IF NOT EXISTS {schema}")
        return spark

    @staticmethod
    def stop(spark: SparkSession) -> None:
        """Stop Spark and its JVM. The local metastore accepts one process at a time."""
        gateway = spark.sparkContext._gateway
        spark.stop()
        gateway.shutdown()
        gateway.proc.stdin.close()
        gateway.proc.wait(timeout=60)
        SparkContext._gateway = SparkContext._jvm = None

    def run_pipeline(self) -> None:
        """Run pipeline/facility.py with the open-source pipeline runner."""
        code = Path(__file__).resolve().parents[2] / "pipeline"
        spec = self.root / "spark-pipeline.yml"
        spec.write_text(
            "name: facility\n"
            f"storage: file://{self.root}/checkpoints\n"
            "catalog: spark_catalog\n"
            "database: ops\n"
            "libraries:\n"
            "  - glob:\n"
            "      include: transformations/**\n"
            "configuration:\n"
            f"  facility.landing: {self.landing}\n"
            "  facility.reader: text\n",
            "utf-8",
        )
        shutil.copytree(code, self.root / "transformations", dirs_exist_ok=True)
        runner = Path(sys.executable).with_name("spark-pipelines")
        env = os.environ | {"SPARK_CONF_DIR": str(self.root / "conf")}
        done = subprocess.run(  # noqa: S603
            [str(runner), "run", "--spec", str(spec)],
            env=env,
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        (self.root / "pipeline.log").write_text(done.stdout + done.stderr, "utf-8")
        if done.returncode:
            raise RuntimeError(f"The pipeline failed. See {self.root}/pipeline.log")
