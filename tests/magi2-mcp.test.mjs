import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import test from 'node:test';
import { createMagiMcp } from '../mcp/magi2.mjs';

const require = createRequire(new URL('../mcp/magi2.mjs', import.meta.url));
const { Client } = require('@modelcontextprotocol/sdk/client/index.js');
const { StreamableHTTPClientTransport } = require('@modelcontextprotocol/sdk/client/streamableHttp.js');

async function listen(server) {
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  return 'http://127.0.0.1:' + server.address().port;
}

test('Magi-2 MCP protects the connector and shares resolution settings and job results with the Page', async () => {
  const code = 'a'.repeat(48);
  const jobId = '91ef0519-adbf-43b0-bf62-cc0a1bc18cf3';
  const image = 'magi2-reference/' + 'a'.repeat(32) + '.png';
  const imageBytes = Buffer.alloc(12 * 1024 * 1024, 0x2a);
  let submitted;
  const fakePage = createServer(async (req, res) => {
    res.setHeader('Content-Type', 'application/json');
    if (req.url === '/api/magi2/status') return res.end('{"ready":true}');
    if (req.url === '/api/magi2/reference') {
      assert.equal(req.headers['x-magi2-page'], '1');
      assert.equal(req.headers['content-type'], 'application/octet-stream');
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      assert.deepEqual(Buffer.concat(chunks), imageBytes);
      return res.end(JSON.stringify({ reference_image: image }));
    }
    if (req.url === '/api/magi2/references') {
      assert.equal(req.headers['x-magi2-page'], '1');
      return res.end(JSON.stringify({ references: [{ image }] }));
    }
    if (req.url === '/api/magi2/generate') {
      assert.equal(req.headers['x-magi2-page'], '1');
      let body = '';
      for await (const chunk of req) body += chunk;
      submitted = JSON.parse(body);
      return res.end(JSON.stringify({ job_id: jobId, seed: 12 }));
    }
    if (req.url === '/api/magi2/jobs/' + jobId) {
      return res.end(JSON.stringify({ state: 'done', video: { url: '/api/comfy/view?filename=test.mp4' } }));
    }
    res.statusCode = 404;
    res.end('{}');
  });
  const publicPage = 'https://magi-pod.example';
  const mcp = createMagiMcp({ code, pageBase: await listen(fakePage), publicPage });
  const endpoint = await listen(mcp);
  const client = new Client({ name: 'magi2-test', version: '1.0.0' });
  try {
    assert.equal((await fetch(endpoint + '/mcp/incorrect', { method: 'POST' })).status, 404);
    await client.connect(new StreamableHTTPClientTransport(new URL(endpoint + '/mcp/' + code)));
    assert.deepEqual((await client.listTools()).tools.map(tool => tool.name), [
      'magi2_status', 'magi2_upload_image', 'magi2_list_references', 'kendo_upload_from_url', 'magi2_generate', 'magi2_job_status',
    ]);
    const upload = await client.callTool({
      name: 'magi2_upload_image', arguments: { base64: imageBytes.toString('base64') },
    });
    assert.equal(upload.structuredContent?.reference_image, image);
    const list = await client.callTool({ name: 'magi2_list_references', arguments: {} });
    assert.deepEqual(list.structuredContent.references, [{ image }]);
    const blocked = await client.callTool({ name: 'kendo_upload_from_url', arguments: { urls: ['https://169.254.169.254/file.png'] } });
    assert.deepEqual(blocked.structuredContent, { uploaded: [], failed: [{ index: 1, error: 'Use a public image host' }] });
    const invalid = await client.callTool({ name: 'magi2_upload_image', arguments: { base64: 'invalid!' } });
    assert.equal(invalid.isError, true);
    const state = await client.callTool({ name: 'magi2_status', arguments: {} });
    assert.deepEqual(state.structuredContent.resolutions, ['540p', '1080p']);
    assert.equal(state.structuredContent.max_reference_images, 10);
    assert.equal(state.structuredContent.duration_seconds, 10);
    assert.equal(state.structuredContent.default_preview_steps, 100);
    assert.equal(state.structuredContent.default_refiner_steps, 5);
    const defaults = await client.callTool({
      name: 'magi2_generate', arguments: { prompt: 'Wind over the coast' },
    });
    assert.equal(defaults.structuredContent.job_id, jobId);
    assert.equal(submitted.resolution, '1080p');
    assert.equal(submitted.preview_steps, 100);
    assert.equal(submitted.refiner_steps, 5);
    const references = [
      { image: 'magi2-reference/' + 'a'.repeat(32) + '.png', role: 'subject' },
      { image: 'magi2-reference/' + 'b'.repeat(32) + '.png', role: 'location' },
    ];
    const generation = await client.callTool({
      name: 'magi2_generate', arguments: { prompt: 'Wind over the coast', seed: 12, resolution: '540p', preview_steps: 20, references },
    });
    assert.equal(generation.structuredContent.job_id, jobId);
    assert.equal(submitted.resolution, '540p');
    assert.equal(submitted.preview_steps, 20);
    assert.equal(submitted.seed, 12);
    assert.deepEqual(submitted.references, references);
    const job = await client.callTool({ name: 'magi2_job_status', arguments: { job_id: jobId } });
    assert.equal(job.structuredContent.video.url, publicPage + '/api/comfy/view?filename=test.mp4');
  } finally {
    await client.close();
    await Promise.all([new Promise(resolve => mcp.close(resolve)), new Promise(resolve => fakePage.close(resolve))]);
  }
});
