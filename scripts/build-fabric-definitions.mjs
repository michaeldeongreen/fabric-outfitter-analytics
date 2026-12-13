import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../data/fabric/', import.meta.url));
const workspace = '00000000-0000-0000-0000-000000000000';
const lakehouse = 'c89e23e6-74d9-4d08-8a2c-f8a018c317c5';
const model = 'fb2335e7-ec2e-40a3-a3b6-dce69c643b56';
const notebookConnection = '11111111-1111-4111-8111-111111111111';
const refreshConnection = '22222222-2222-4222-8222-222222222222';
const domains = [
  {
    name: 'Reservations', table: 'reservations', key: 'booking_id',
    columns: [['booking_id', 'string'], ['equipment', 'string'], ['status', 'string']],
    dataflow: '3e2d8445-4874-4deb-8d25-5792e184ca08',
    notebook: '5bcbcb68-dacf-4c62-9a4a-99e04514b92d',
    metric: 'data.filter("status = \'confirmed\'").count()', expected: 2,
  },
  {
    name: 'GearSales', table: 'gear_sales', key: 'line_id',
    columns: [['line_id', 'string'], ['gear', 'string'], ['units', 'double'], ['unit_price_cents', 'double']],
    dataflow: 'ca15e896-3650-4dff-b3d8-52ced537f1a7',
    notebook: '85e758ca-44e1-4bbe-a384-ef32d40aecf8',
    metric: 'int(data.selectExpr("sum(units * unit_price_cents) AS value").first().value)', expected: 11350,
  },
  {
    name: 'EquipmentMaintenance', table: 'equipment_maintenance', key: 'work_order',
    columns: [['work_order', 'string'], ['status', 'string'], ['cost_cents', 'double']],
    dataflow: 'd4056818-80b9-4a94-bf87-ef9651e9798c',
    notebook: '438c498c-6e62-456f-bcdf-51f99c1b34b3',
    metric: 'int(data.filter("status = \'completed\'").selectExpr("sum(cost_cents) AS value").first().value)', expected: 9500,
  },
];

function write(path, content) {
  const target = join(root, path);
  mkdirSync(join(target, '..'), { recursive: true });
  writeFileSync(target, content.endsWith('\n') ? content : `${content}\n`);
}

function json(path, value) {
  write(path, JSON.stringify(value, null, 2));
}

function platform(name, type, logicalId) {
  const folder = `${name}.${type}`;
  json(`${folder}/.platform`, {
    $schema: 'https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json',
    metadata: { type, displayName: name },
    config: { version: '2.0', logicalId },
  });
  return folder;
}

function tableDefinition(table, columns, expression, semantic) {
  return `table ${table}\n${semantic ? `\tsourceLineageTag: [dbo].[${table}]\n` : ''}${
    columns.map(([name, type]) =>
      `\n\tcolumn ${name}\n\t\tdataType: ${type}\n\t\tsummarizeBy: none\n\t\tsourceColumn: ${name}\n`).join('')
  }\n\tpartition ${table} = entity\n\t\tmode: directLake\n\t\tsource\n\t\t\tentityName: ${table}\n\t\t\texpressionSource: '${expression}'\n`;
}

const library = platform('OutfitterConfig', 'VariableLibrary', '11d6f42b-f6fc-4c35-9838-db34ca97fcfb');
json(`${library}/variables.json`, {
  $schema: 'https://developer.microsoft.com/json-schemas/fabric/item/variableLibrary/definition/variables/1.0.0/schema.json',
  variables: [
    { name: 'WorkspaceId', type: 'String', value: workspace },
    { name: 'LakehouseId', type: 'String', value: lakehouse },
  ],
});
json(`${library}/settings.json`, {
  $schema: 'https://developer.microsoft.com/json-schemas/fabric/item/variableLibrary/definition/settings/1.0.0/schema.json',
  valueSetsOrder: ['Test'],
});
json(`${library}/valueSets/Test.json`, {
  $schema: 'https://developer.microsoft.com/json-schemas/fabric/item/variableLibrary/definition/valueSet/1.0.0/schema.json',
  name: 'Test',
  variableOverrides: [{ name: 'WorkspaceId', value: workspace }],
});

for (const domain of domains) {
  const folder = platform(`${domain.name}Read`, 'Notebook', domain.notebook);
  write(`${folder}/notebook-content.py`, `# Fabric notebook source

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
    f"{config.LakehouseId}/Tables/${domain.table}"
)
data = spark.read.format("delta").load(path)
rows = data.count()
assert rows == 3, f"Expected 3 ${domain.table} rows, got {rows}"
assert data.filter("${domain.key} IS NULL").count() == 0, "Null entity key"
assert data.select("${domain.key}").distinct().count() == rows, "Duplicate entity key"
value = ${domain.metric}
assert value == ${domain.expected}, f"Unexpected ${domain.table} metric: {value}"
display(data)
notebookutils.notebook.exit(json.dumps({"table": "${domain.table}", "rows": rows, "metric": value}))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
`);
}

const semantic = platform('OutfitterAnalytics', 'SemanticModel', model);
json(`${semantic}/definition.pbism`, { version: '4.2', settings: {} });
write(`${semantic}/definition/database.tmdl`, 'database\n\tcompatibilityLevel: 1606\n');
write(`${semantic}/definition/model.tmdl`, `model Model
\tculture: en-US
\tdefaultPowerBIDataSourceVersion: powerBI_V3
\tsourceQueryCulture: en-US

annotation PBI_ProTooling = ["DirectLakeOnOneLakeInWeb"]

${[...domains.map(({ table }) => table), 'outfitter_metrics'].map((table) => `ref table ${table}`).join('\n')}
`);
const expression = `expression 'OutfitterLake' =
\t\tlet
\t\t    Source = AzureStorage.DataLake("https://onelake.dfs.fabric.microsoft.com/${workspace}/${lakehouse}", [HierarchicalNavigation=true])
\t\tin
\t\t    Source
`;
write(`${semantic}/definition/expressions.tmdl`, expression);
for (const domain of domains) {
  write(`${semantic}/definition/tables/${domain.table}.tmdl`, tableDefinition(domain.table, domain.columns, 'OutfitterLake', true));
}
write(`${semantic}/definition/tables/outfitter_metrics.tmdl`,
  tableDefinition('outfitter_metrics', [['metric', 'string'], ['metric_value', 'int64']], 'OutfitterLake', true));

const ontology = platform('OutfitterOntology', 'Ontology', 'ba34799d-6d3c-472c-b360-b9b4f2d5a35c');
write(`${ontology}/database.tmdl`, 'database\n\tcompatibilityLevel: 1000000\n');
write(`${ontology}/model.tmdl`, `model Model

${domains.map(({ table }) => `ref table ${table}`).join('\n')}

${domains.map(({ name }) => `ref entity ${name}`).join('\n')}

ref namespace default
`);
write(`${ontology}/namespaces/default.tmdl`, 'namespace default\n\tlineageTag: default\n');
write(`${ontology}/expressions.tmdl`, expression);
for (const domain of domains) {
  write(`${ontology}/tables/${domain.table}.tmdl`, tableDefinition(domain.table, domain.columns, 'OutfitterLake', false));
  write(`${ontology}/entities/${domain.name}.tmdl`, `entity ${domain.name}
\tbackingTable: ${domain.table}
\tkeyProperty: ${domain.key}
${domain.columns.map(([name, type]) => `
\tproperty ${name}
\t\tdataType: ${type}

\t\tbackingConfiguration
\t\t\tvalueColumn: ${domain.table}.${name}
`).join('')}`);
}

const pipeline = platform('OutfitterRefresh', 'DataPipeline', 'dc48fa58-3e73-45d7-957f-8b5dc6fb4a92');
const policy = { timeout: '0.01:00:00', retry: 0, retryIntervalInSeconds: 30, secureInput: false, secureOutput: false };
const success = (activity) => ({ activity, dependencyConditions: ['Succeeded'] });
json(`${pipeline}/pipeline-content.json`, {
  properties: {
    activities: [
      ...domains.map((domain) => ({
        name: `Refresh${domain.name}`, type: 'RefreshDataflow', policy, dependsOn: [],
        typeProperties: { dataflowType: 'DataflowFabric', workspaceId: workspace, dataflowId: domain.dataflow, notifyOption: 'NoNotification' },
      })),
      ...domains.map((domain) => ({
        name: `Read${domain.name}`, type: 'TridentNotebook', policy,
        dependsOn: [success(`Refresh${domain.name}`)],
        typeProperties: { workspaceId: workspace, notebookId: domain.notebook },
        externalReferences: { connection: notebookConnection },
      })),
      {
        name: 'ComputeMetrics', type: 'TridentNotebook', policy,
        dependsOn: domains.map((domain) => success(`Read${domain.name}`)),
        typeProperties: { workspaceId: workspace, notebookId: '88691058-dbfd-449c-b234-df00de3b05ea' },
        externalReferences: { connection: notebookConnection },
      },
      {
        name: 'RefreshAnalytics', type: 'PBISemanticModelRefresh', policy,
        dependsOn: [success('ComputeMetrics')],
        typeProperties: {
          method: 'POST', groupId: workspace, datasetId: model, commitMode: 'Transactional',
          waitOnCompletion: true, operationType: 'SemanticModelRefresh', timeout: '00:10:00',
        },
        externalReferences: { connection: refreshConnection },
      },
    ],
  },
});
