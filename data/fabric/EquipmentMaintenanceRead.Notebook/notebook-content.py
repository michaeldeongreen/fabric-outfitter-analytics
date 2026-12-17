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

config = notebookutils.variableLibrary.getLibrary("OutfitterConfig")
path = (
    f"abfss://{config.WorkspaceId}@onelake.dfs.fabric.microsoft.com/"
    f"{config.LakehouseId}/Tables/equipment_maintenance"
)
data = spark.read.format("delta").load(path)
rows = data.count()
assert rows == 3, f"Expected 3 equipment_maintenance rows, got {rows}"
assert data.filter("work_order IS NULL").count() == 0, "Null entity key"
assert data.select("work_order").distinct().count() == rows, "Duplicate entity key"
value = int(data.filter("status = 'completed'").selectExpr("sum(cost_cents) AS value").first().value)
assert value == 9500, f"Unexpected equipment_maintenance metric: {value}"
display(data)
notebookutils.notebook.exit(json.dumps({"table": "equipment_maintenance", "rows": rows, "metric": value}))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
