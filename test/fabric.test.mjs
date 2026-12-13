import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';
import { renderFabric } from '../scripts/render-fabric.mjs';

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
    if (!folder.includes('.')) continue;
    if (folder === 'parameter.yml') continue;
    const { metadata: { type, displayName }, config: { logicalId } } = json(`${folder}/.platform`);
    assert.equal(folder, `${displayName}.${type}`);
    assert.match(logicalId, /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i);
    assert.ok(!ids.has(logicalId), `Duplicate logical ID for ${folder}`);
    ids.add(logicalId);
  }
});

test('domain models and ontology expose the same three keyed synthetic tables', () => {
  const domains = [
    ['Reservations', 'reservations', 'booking_id'],
    ['GearSales', 'gear_sales', 'line_id'],
    ['EquipmentMaintenance', 'equipment_maintenance', 'work_order'],
  ];
  for (const [name, table, key] of domains) {
    const ontology = read(`OutfitterOntology.Ontology/entities/${name}.tmdl`);
    assert.ok(ontology.includes(`backingTable: ${table}`));
    assert.ok(ontology.includes(`keyProperty: ${key}`));
    const model = read(`OutfitterAnalytics.SemanticModel/definition/tables/${table}.tmdl`);
    assert.ok(model.includes(`column ${key}`));
    assert.ok(model.includes(`entityName: ${table}`));
    assert.ok(model.includes('mode: directLake'));
    const notebook = read(`${name}Read.Notebook/notebook-content.py`);
    assert.ok(notebook.includes('getLibrary("OutfitterConfig")'));
    assert.ok(notebook.includes(`Tables/${table}`));
    assert.ok(notebook.includes(`data.select("${key}").distinct().count()`));
  }
});

test('pipeline validates each refresh and waits for transactional semantic refresh', () => {
  const { properties: { activities } } = json('OutfitterRefresh.DataPipeline/pipeline-content.json');
  assert.equal(activities.length, 8);
  for (const domain of ['Reservations', 'GearSales', 'EquipmentMaintenance']) {
    const refresh = activities.find(({ name }) => name === `Refresh${domain}`);
    const read = activities.find(({ name }) => name === `Read${domain}`);
    assert.equal(refresh.type, 'RefreshDataflow');
    assert.deepEqual(refresh.dependsOn, []);
    assert.deepEqual(read.dependsOn, [{ activity: refresh.name, dependencyConditions: ['Succeeded'] }]);
  }
  const metrics = activities.find(({ name }) => name === 'ComputeMetrics');
  assert.deepEqual(metrics.dependsOn.map(({ activity }) => activity),
    ['ReadReservations', 'ReadGearSales', 'ReadEquipmentMaintenance']);
  const refresh = activities.find(({ name }) => name === 'RefreshAnalytics');
  assert.deepEqual(refresh.dependsOn, [{ activity: metrics.name, dependencyConditions: ['Succeeded'] }]);
  assert.equal(refresh.typeProperties.waitOnCompletion, true);
  assert.equal(refresh.typeProperties.commitMode, 'Transactional');
  assert.ok(activities.every(({ externalReferences }) => externalReferences === undefined));
});

test('target renderer binds source identities and refuses unresolved or zero targets', () => {
  const folder = 'OutfitterConfig.VariableLibrary';
  const workspace = '10101010-1010-4010-8010-101010101010';
  const lakehouse = '20202020-2020-4020-8020-202020202020';
  const bindings = {
    '00000000-0000-0000-0000-000000000000': workspace,
    'c89e23e6-74d9-4d08-8a2c-f8a018c317c5': lakehouse,
  };
  const rendered = renderFabric(folder, bindings);
  const part = rendered.definition.parts.find(({ path }) => path === 'variables.json');
  const variables = JSON.parse(Buffer.from(part.payload, 'base64')).variables;
  assert.deepEqual(variables.map(({ value }) => value), [workspace, lakehouse]);
  assert.throws(() => renderFabric(folder, {}), /Missing target binding/);
  assert.throws(() => renderFabric(folder, { ...bindings, [Object.keys(bindings)[0]]: Object.keys(bindings)[0] }), /Invalid target binding/);
  assert.throws(() => renderFabric('../', bindings), /Choose a tracked/);
});

test('pipeline renderer requires separate runtime Notebook and model-refresh connections', () => {
  const folder = 'OutfitterRefresh.DataPipeline';
  const source = read(`${folder}/pipeline-content.json`);
  const bindings = Object.fromEntries([...source.matchAll(/[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}/gi)]
    .map(([id]) => [id, '30303030-3030-4030-8030-303030303030']));
  assert.throws(() => renderFabric(folder, bindings), /Missing target binding for 11111111/);
  bindings['11111111-1111-4111-8111-111111111111'] = '40404040-4040-4040-8040-404040404040';
  assert.throws(() => renderFabric(folder, bindings), /Missing target binding for 22222222/);
  bindings['22222222-2222-4222-8222-222222222222'] = '50505050-5050-4050-8050-505050505050';
  const rendered = renderFabric(folder, bindings);
  const part = rendered.definition.parts.find(({ path }) => path === 'pipeline-content.json');
  const { properties: { activities } } = JSON.parse(Buffer.from(part.payload, 'base64'));
  assert.equal(activities.find(({ name }) => name === 'ComputeMetrics').externalReferences.connection,
    bindings['11111111-1111-4111-8111-111111111111']);
  assert.equal(activities.find(({ name }) => name === 'RefreshAnalytics').externalReferences.connection,
    bindings['22222222-2222-4222-8222-222222222222']);
});

test('model renderer replaces the nonsecret Dev defaults before another target is imported', () => {
  const folder = 'OutfitterAnalytics.SemanticModel';
  const workspace = '60606060-6060-4060-8060-606060606060';
  const lakehouse = '70707070-7070-4070-8070-707070707070';
  const bindings = {
    '4e0cd57d-6b72-4c10-95fa-0bc052405022': workspace,
    '881333ea-e30b-46a3-a46b-7e04d796fa98': lakehouse,
  };
  const rendered = renderFabric(folder, bindings);
  const part = rendered.definition.parts.find(({ path }) => path === 'definition/expressions.tmdl');
  const expression = Buffer.from(part.payload, 'base64').toString('utf8');
  assert.ok(expression.includes(`/${workspace}/${lakehouse}`));
  assert.throws(() => renderFabric(folder, {}), /Missing target binding/);
});
