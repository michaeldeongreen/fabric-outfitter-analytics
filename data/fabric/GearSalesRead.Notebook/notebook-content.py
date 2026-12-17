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
    f"{config.LakehouseId}/Tables/gear_sales"
)
data = spark.read.format("delta").load(path)
rows = data.count()
assert rows == 3, f"Expected 3 gear_sales rows, got {rows}"
assert data.filter("line_id IS NULL").count() == 0, "Null entity key"
assert data.select("line_id").distinct().count() == rows, "Duplicate entity key"
value = int(data.selectExpr("sum(units * unit_price_cents) AS value").first().value)
assert value == 11350, f"Unexpected gear_sales metric: {value}"
display(data)
notebookutils.notebook.exit(json.dumps({"table": "gear_sales", "rows": rows, "metric": value}))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
