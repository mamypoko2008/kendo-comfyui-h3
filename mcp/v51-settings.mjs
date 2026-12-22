import { z } from 'zod';
import { readFileSync, writeFileSync, renameSync } from 'node:fs';
import { join } from 'node:path';

const factory = { steps: 10, duration: 5, megapixels: '0.7', ratio: '9:16', seed: null };
const steps = [8, 10, 20, 40];
const sizes = ['0.4', '0.7', '1', '1.2', '1.5', '2'];
const ratios = ['9:16', '16:9', '1:1'];
const schema = z.strictObject({
  steps: z.literal(steps),
  duration: z.number().min(5).max(15),
  megapixels: z.enum(sizes),
  ratio: z.enum(ratios),
  seed: z.number().int().min(0).max(4294967295).nullable().describe('null for random, 0 to 4294967295 for fixed'),
});
const file = () => join(process.env.KENDO_V5_ROOT, 'generation-defaults.json');
function read() {
  try { return schema.parse(JSON.parse(readFileSync(file(), 'utf8'))); }
  catch (error) {
    if (error.code === 'ENOENT') return { ...factory };
    throw Error('Cannot load generation defaults. Check the file or use kendo_v5_reset_settings.');
  }
}
function save(settings) {
  const data = schema.parse(settings);
  writeFileSync(file() + '.tmp', JSON.stringify(data), {mode: 0o600});
  renameSync(file() + '.tmp', file());
  return {defaults: data};
}
export function registerSettings(tool) {
  tool('kendo_v5_get_settings', 'Read the model, workflow and saved generation defaults on this instance.', {}, () => ({
    model: '10Eros Max v1.0 hybrid INT8 HQ', turbo_lora: true, upscale: 'Kandinsky Video SR 2x',
    defaults: read(), supported: {steps, megapixels: sizes, ratios, duration_seconds: [5, 15]},
    references: {min_total: 1, max_images: 9, max_video: 1, max_audio: 3},
  }), {readOnlyHint: true});
  tool('kendo_v5_set_settings', 'Save generation defaults for all clients of this instance. Only supplied fields change. Does not queue jobs.',
    schema.partial().shape, changes => {
      if (!Object.keys(changes).length) throw Error('Supply at least one setting.');
      return save({...read(), ...changes});
    }, {destructiveHint: false, idempotentHint: true});
  tool('kendo_v5_reset_settings', 'Restore generation defaults to 10 steps, 5 s, 0.7 MP, 9:16, random seed.', {},
    () => save(factory), {idempotentHint: true});
}
export function withSettings(params) {
  const merged = {...read(), ...params};
  if (merged.seed === null) delete merged.seed;
  return merged;
}
