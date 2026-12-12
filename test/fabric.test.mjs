import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';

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
