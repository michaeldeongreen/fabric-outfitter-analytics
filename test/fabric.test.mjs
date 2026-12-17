import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';
import { renderFabric } from '../scripts/render-fabric.mjs';

const root = new URL('../data/fabric/', import.meta.url);
const read = (path) => readFileSync(new URL(path, root), 'utf8');
const json = (path) => JSON.parse(read(path));

function fixture(table) {
  const sql = readFileSync(new URL('../data/sql/seed.sql', import.meta.url), 'utf8');
  const match = sql.match(new RegExp(`INSERT INTO dbo\\.${table} \\([^;]+?\\) VALUES\\s*([\\s\\S]+?);`));
  assert.ok(match, `Expected SQL seed rows for ${table}`);
  return [...match[1].matchAll(/\(([^()]*)\)/g)].map(([, row]) =>
    [...row.matchAll(/'([^']*)'|(\d+)/g)].map(([, text, number]) => text ?? Number(number)));
}

test('synthetic fixture data yields the stated acceptance metrics', () => {
  const reservations = fixture('reservations');
  const sales = fixture('gear_sales');
  const maintenance = fixture('equipment_maintenance');
  assert.deepEqual([reservations.length, sales.length, maintenance.length], [3, 3, 3]);
  assert.equal(reservations.filter(([, , status]) => status === 'confirmed').length, 2);
  assert.equal(sales.reduce((sum, [, , units, cents]) => sum + units * cents, 0), 11350);
  assert.equal(maintenance.filter(([, status]) => status === 'completed').reduce((sum, [, , cents]) => sum + cents, 0), 9500);
});

test('dataflows bind Azure SQL sources separately from Lakehouse destinations', () => {
  for (const [item, table] of [['Reservations', 'reservations'], ['GearSales', 'gear_sales'], ['EquipmentMaintenance', 'equipment_maintenance']]) {
    const folder = `${item}.Dataflow`;
    const metadata = json(`${folder}/queryMetadata.json`);
    const source = metadata.connections.find(({ kind }) => kind === 'SQL');
    const destination = metadata.connections.find(({ kind }) => kind === 'Lakehouse');
    const mashup = read(`${folder}/mashup.pq`);
    assert.equal(metadata.queriesMetadata[table].queryName, table);
    assert.ok(source && destination);
    const [server, database] = source.path.split(';');
    assert.ok(mashup.includes(`Sql.Database("${server}", "${database}")`));
    assert.ok(mashup.includes(`Schema = "dbo", Item = "${table}"`));
    assert.ok(mashup.includes('Lakehouse.Contents('));
    assert.ok(!mashup.includes('#table('));
    assert.notEqual(JSON.parse(source.connectionId).DatasourceId, JSON.parse(destination.connectionId).DatasourceId);
  }
});

test('Fabric items have distinct, valid logical IDs and matching folders', () => {
  const ids = new Set();
  for (const { name: folder } of readdirSync(root, { withFileTypes: true }).filter((entry) => entry.isDirectory())) {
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
    '142a14dd-a76d-4f82-9063-4b6206912be6': '142a14dd-a76d-4f82-9063-4b6206912be6',
  };
  const rendered = renderFabric(folder, bindings);
  const part = rendered.definition.parts.find(({ path }) => path === 'variables.json');
  const variables = JSON.parse(Buffer.from(part.payload, 'base64')).variables;
  assert.deepEqual(variables.map(({ value }) => value), [workspace, lakehouse]);
  assert.throws(() => renderFabric(folder, {}), /Missing target binding/);
  assert.throws(() => renderFabric(folder, { ...bindings, [Object.keys(bindings)[0]]: Object.keys(bindings)[0] }), /Invalid target binding/);
  assert.throws(() => renderFabric('../', bindings), /Choose a tracked/);
});

test('Test value set overrides the workspace without seeding a Dev Lakehouse ID', () => {
  const folder = 'OutfitterConfig.VariableLibrary';
  assert.deepEqual(json(`${folder}/settings.json`).valueSetsOrder, ['Test']);
  assert.deepEqual(json(`${folder}/valueSets/Test.json`).variableOverrides, [{
    name: 'WorkspaceId',
    value: '142a14dd-a76d-4f82-9063-4b6206912be6',
  }]);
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
