import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const root = new URL('../data/bootstrap/', import.meta.url);
const uuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const environmentKeys = {
  workspaceId: 'FABRIC_WORKSPACE_ID',
  lakehouseId: 'FABRIC_LAKEHOUSE_ID',
  reservationsId: 'FABRIC_RESERVATIONS_ID',
  gearSalesId: 'FABRIC_GEAR_SALES_ID',
  maintenanceId: 'FABRIC_MAINTENANCE_ID',
  notebookId: 'FABRIC_NOTEBOOK_ID',
  notebookConnectionId: 'FABRIC_NOTEBOOK_CONNECTION_ID',
};

const definitions = {
  pipeline: {
    displayName: 'OutfitterRefresh',
    files: [['pipeline-content.json', 'OutfitterRefresh.pipeline.json']],
  },
  model: {
    displayName: 'OutfitterAnalytics',
    format: 'TMDL',
    files: [
      ['definition.pbism', 'OutfitterAnalytics/definition.pbism'],
      ['definition/database.tmdl', 'OutfitterAnalytics/definition/database.tmdl'],
      ['definition/model.tmdl', 'OutfitterAnalytics/definition/model.tmdl'],
      ['definition/expressions.tmdl', 'OutfitterAnalytics/definition/expressions.tmdl'],
      ['definition/tables/outfitter_metrics.tmdl', 'OutfitterAnalytics/definition/tables/outfitter_metrics.tmdl'],
    ],
  },
};

export function renderBootstrap(kind, environment) {
  const definition = definitions[kind];
  if (!definition) throw new Error('Choose pipeline or model.');

  const parts = definition.files.map(([path, source]) => {
    const text = readFileSync(new URL(source, root), 'utf8').replace(
      /\{\{(\w+)\}\}/g,
      (_, name) => {
        const key = environmentKeys[name];
        const value = environment[key];
        if (!key || !uuid.test(value ?? '') || /^0{8}(?:-0{4}){3}-0{12}$/.test(value)) {
          throw new Error(`A valid nonzero ${key ?? name} is required.`);
        }
        return value;
      },
    );
    return { path, payload: Buffer.from(text, 'utf8').toString('base64'), payloadType: 'InlineBase64' };
  });
  return {
    displayName: definition.displayName,
    definition: {
      ...(definition.format && { format: definition.format }),
      parts,
    },
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  process.stdout.write(`${JSON.stringify(renderBootstrap(process.argv[2], process.env), null, 2)}\n`);
}
