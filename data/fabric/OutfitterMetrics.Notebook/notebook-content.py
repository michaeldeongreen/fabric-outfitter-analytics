# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# CELL ********************

import json

lakehouse = notebookutils.lakehouse.get("OutfitterLakehouse")
tables = (
    f"abfss://{lakehouse.workspaceId}@onelake.dfs.fabric.microsoft.com/"
    f"{lakehouse.id}/Tables"
)
for name in ("reservations", "gear_sales", "equipment_maintenance"):
    spark.read.format("delta").load(f"{tables}/{name}").createOrReplaceTempView(name)

metrics = spark.sql("""
    SELECT 'confirmed_bookings' AS metric, COUNT(*) AS metric_value
    FROM reservations WHERE status = 'confirmed'
    UNION ALL
    SELECT 'line_sales_cents', CAST(SUM(units * unit_price_cents) AS BIGINT)
    FROM gear_sales
    UNION ALL
    SELECT 'completed_maintenance_cents', CAST(SUM(cost_cents) AS BIGINT)
    FROM equipment_maintenance WHERE status = 'completed'
""")
output = f"{tables}/outfitter_metrics"
metrics.write.format("delta").mode("overwrite").save(output)
saved_metrics = spark.read.format("delta").load(output)
display(saved_metrics)
notebookutils.notebook.exit(
    json.dumps({row.metric: row.metric_value for row in saved_metrics.collect()})
)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
