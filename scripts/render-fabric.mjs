import { readdirSync, readFileSync } from 'node:fs';
import { join, relative, resolve, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = fileURLToPath(new URL('../data/fabric/', import.meta.url));
const uuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const zero = '00000000-0000-0000-0000-000000000000';

function files(directory) {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const path = join(directory, entry.name);
    return entry.isDirectory() ? files(path) : [path];
  });
}

export function renderFabric(folder, bindings) {
  if (!readdirSync(root).includes(folder)) throw new Error('Choose a tracked Fabric item folder.');
  const directory = join(root, folder);
  const platform = JSON.parse(readFileSync(join(directory, '.platform'), 'utf8'));
  const replacements = new Map(Object.entries(bindings));
  const target = (id, path) => {
    if (!replacements.has(id)) throw new Error(`Missing target binding for ${id} in ${path}.`);
    const value = replacements.get(id);
    if (!uuid.test(value ?? '') || value === zero) throw new Error(`Invalid target binding for ${id}.`);
    return value;
  };
  return {
    displayName: platform.metadata.displayName,
    definition: {
      ...(platform.metadata.type === 'SemanticModel' && { format: 'TMDL' }),
      parts: files(directory).map((file) => {
        const path = relative(directory, file).split(sep).join('/');
        let text = readFileSync(file, 'utf8');
        if (path !== '.platform') {
          text = text.replace(/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}/gi, (id) => target(id, path));
          if (path === 'pipeline-content.json') {
            const pipeline = JSON.parse(text);
            for (const activity of pipeline.properties.activities) {
              const connection = activity.type === 'TridentNotebook'
                ? '11111111-1111-4111-8111-111111111111'
                : activity.type === 'PBISemanticModelRefresh' ? '22222222-2222-4222-8222-222222222222' : null;
              if (connection) activity.externalReferences = { connection: target(connection, path) };
            }
            text = JSON.stringify(pipeline, null, 2);
          }
        }
        return { path, payload: Buffer.from(text).toString('base64'), payloadType: 'InlineBase64' };
      }),
    },
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const bindings = JSON.parse(readFileSync(process.argv[3], 'utf8'));
  process.stdout.write(`${JSON.stringify(renderFabric(process.argv[2], bindings), null, 2)}\n`);
}
