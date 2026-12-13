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
    f"{config.LakehouseId}/Tables/reservations"
)
data = spark.read.format("delta").load(path)
rows = data.count()
assert rows == 3, f"Expected 3 reservations rows, got {rows}"
assert data.filter("booking_id IS NULL").count() == 0, "Null entity key"
assert data.select("booking_id").distinct().count() == rows, "Duplicate entity key"
value = data.filter("status = 'confirmed'").count()
assert value == 2, f"Unexpected reservations metric: {value}"
display(data)
notebookutils.notebook.exit(json.dumps({"table": "reservations", "rows": rows, "metric": value}))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
