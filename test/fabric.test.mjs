import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';
import { renderBootstrap } from '../scripts/render-bootstrap.mjs';

const root = new URL('../data/fabric/', import.meta.url);
const read = (path) => readFileSync(new URL(path, root), 'utf8');
const json = (path) => JSON.parse(read(path));

function fixture(item, query) {
  const folder = `${item}.Dataflow`;
  const metadata = json(`${folder}/queryMetadata.json`);
  assert.equal(metadata.queriesMetadata[query].queryName, query);
  assert.equal(metadata.connections, undefined);
  const mashup = read(`${folder}/mashup.pq`);
  const pattern = new RegExp(`^section Section1;\\s+shared ${query} =\\s+#table\\(\\s+type table \\[[^\\]]+\\],\\s+\\{([\\s\\S]+)\\}\\s+\\);\\s*$`);
  const match = mashup.match(pattern);
  assert.ok(match, `Expected an inline fixture for ${query}`);
  return JSON.parse(`[${match[1].replaceAll('{', '[').replaceAll('}', ']')}]`);
}

test('synthetic fixture data yields the stated acceptance metrics', () => {
  assert.equal(fixture('Reservations', 'reservations').filter(([, , status]) => status === 'confirmed').length, 2);
  assert.equal(fixture('GearSales', 'gear_sales').reduce((sum, [, , units, cents]) => sum + units * cents, 0), 11350);
  assert.equal(fixture('EquipmentMaintenance', 'equipment_maintenance').filter(([, status]) => status === 'completed').reduce((sum, [, , cents]) => sum + cents, 0), 9500);
});

test('Fabric items have distinct, valid logical IDs and matching folders', () => {
  const ids = new Set();
  for (const folder of readdirSync(root)) {
    const { metadata: { type, displayName }, config: { logicalId } } = json(`${folder}/.platform`);
    assert.equal(folder, `${displayName}.${type}`);
    assert.match(logicalId, /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i);
    assert.ok(!ids.has(logicalId), `Duplicate logical ID for ${folder}`);
    ids.add(logicalId);
  }
});

test('bootstrap definitions render target bindings without source workspace IDs', () => {
  const bindings = {
    FABRIC_WORKSPACE_ID: '11111111-1111-4111-8111-111111111111',
    FABRIC_LAKEHOUSE_ID: '22222222-2222-4222-8222-222222222222',
    FABRIC_RESERVATIONS_ID: '33333333-3333-4333-8333-333333333333',
    FABRIC_GEAR_SALES_ID: '44444444-4444-4444-8444-444444444444',
    FABRIC_MAINTENANCE_ID: '55555555-5555-4555-8555-555555555555',
    FABRIC_NOTEBOOK_ID: '66666666-6666-4666-8666-666666666666',
    FABRIC_NOTEBOOK_CONNECTION_ID: '77777777-7777-4777-8777-777777777777',
  };
  const pipeline = renderBootstrap('pipeline', bindings);
  const activities = JSON.parse(Buffer.from(pipeline.definition.parts[0].payload, 'base64')).properties.activities;
  assert.deepEqual(activities.slice(0, 3).map((activity) => activity.typeProperties.dataflowId), [
    bindings.FABRIC_RESERVATIONS_ID, bindings.FABRIC_GEAR_SALES_ID, bindings.FABRIC_MAINTENANCE_ID,
  ]);
  assert.equal(activities[3].typeProperties.notebookId, bindings.FABRIC_NOTEBOOK_ID);
  assert.equal(activities[3].externalReferences.connection, bindings.FABRIC_NOTEBOOK_CONNECTION_ID);
  assert.deepEqual(activities[3].dependsOn.map(({ activity }) => activity), activities.slice(0, 3).map(({ name }) => name));

  const model = renderBootstrap('model', bindings);
  const expression = model.definition.parts.find(({ path }) => path === 'definition/expressions.tmdl');
  const text = Buffer.from(expression.payload, 'base64').toString('utf8');
  assert.ok(text.includes(`${bindings.FABRIC_WORKSPACE_ID}/${bindings.FABRIC_LAKEHOUSE_ID}`));
  assert.ok(!text.includes('{{'));
});

test('bootstrap definitions reject missing and invalid bindings', () => {
  assert.throws(() => renderBootstrap('pipeline', {}), /FABRIC_WORKSPACE_ID/);
  assert.throws(() => renderBootstrap('model', {
    FABRIC_WORKSPACE_ID: '00000000-0000-0000-0000-000000000000',
  }), /FABRIC_WORKSPACE_ID/);
});
