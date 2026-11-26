# Ánh xạ khái niệm (theo tài liệu, chưa chạy thử Fabric/Databricks)

| Ở đây | Databricks | Microsoft Fabric |
|---|---|---|
| Delta trên MinIO | Delta trên S3/ADLS | OneLake (Delta) |
| contracts + meta | Unity Catalog, constraints | Purview |
| dbt + DuckDB | dbt/DLT + Photon | Data Warehouse/Spark |
| Dagster | Workflows | Data Factory |
| Debezium/consumer | DLT apply_changes | Eventstream/Mirroring |
| Gate + Access | Row filter, column mask | OneLake security |
| semantic/ | Metric views | Semantic model |
| OpenLineage events | System tables lineage | Lineage view |
