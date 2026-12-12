# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# CELL ********************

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
metrics.write.mode("overwrite").saveAsTable("outfitter_metrics")
display(metrics)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
