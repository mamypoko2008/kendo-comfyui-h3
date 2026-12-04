import { timingSafeEqual } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { pathToFileURL } from 'node:url';
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { z } from 'zod';
import { importReferenceUrls, referenceUrlInput } from './reference-url.mjs';

const DEFAULT_PREVIEW_STEPS = 100;
const DEFAULT_REFINER_STEPS = 5;
const MAX_BASE64 = 16 * 1024 * 1024;

function sendJSON(res, status, value) {
  res.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' });
  res.end(JSON.stringify(value));
}

export function createMagiMcp({ code, pageBase, publicPage }) {
  const endpoint = Buffer.from('/mcp/' + code);
  async function page(route, settings) {
    const binary = Buffer.isBuffer(settings);
    const response = await fetch(pageBase + '/api/magi2/' + route, {
      signal: AbortSignal.timeout(35000),
      headers: { 'Content-Type': binary ? 'application/octet-stream' : 'application/json', 'X-Magi2-Page': '1' },
      ...(settings && {
        method: 'POST',
        body: binary ? settings : JSON.stringify(settings),
      }),
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || 'Magi-2 is temporarily unavailable');
    return body;
  }

  function register(mcp, name, description, inputSchema, handler) {
    mcp.registerTool(name, { description, inputSchema }, async args => {
      try {
        const data = await handler(args);
        return { content: [{ type: 'text', text: JSON.stringify(data) }], structuredContent: data };
      } catch (error) {
        return { content: [{ type: 'text', text: String(error.message || 'Magi-2 request failed') }], isError: true };
      }
    });
  }

  return createServer(async (req, res) => {
    if (req.method === 'GET' && req.url === '/healthz') return sendJSON(res, 200, { ok: true });
    const path = Buffer.from(req.url?.replace(/\/$/, '') || '');
    if (path.length !== endpoint.length || !timingSafeEqual(path, endpoint)) {
      return sendJSON(res, 404, { error: 'Not found' });
    }
    if (req.method !== 'POST') return sendJSON(res, 405, { error: 'Use Streamable HTTP POST' });
    if (Number(req.headers['content-length']) > MAX_BASE64 + 65536) return sendJSON(res, 413, { error: 'Image is too large' });

    const mcp = new McpServer({ name: 'Magi-2 V.1', version: '1.5.0' });
    register(mcp, 'magi2_status', 'Check model readiness, GPU and the generation queue.', {}, async () => ({
      ...(await page('status')), duration_seconds: 10, resolutions: ['540p', '1080p'], max_reference_images: 10,
      default_preview_steps: DEFAULT_PREVIEW_STEPS, default_refiner_steps: DEFAULT_REFINER_STEPS,
    }));
    register(mcp, 'magi2_upload_image', 'Upload a local PNG, JPEG or WebP reference image up to 12 MB. Read the file on the client and pass its plain base64 bytes. Use the returned reference_image ID in magi2_generate.', {
      base64: z.string().min(4).max(MAX_BASE64),
    }, ({ base64 }) => {
      const bytes = Buffer.from(base64, 'base64');
      if (!bytes.length || bytes.toString('base64') !== base64) throw Error('Supply plain base64 image bytes');
      return page('reference', bytes);
    });
    register(mcp, 'magi2_list_references', 'List reference image IDs already uploaded through the Magi-2 Page or MCP, newest first.', {}, () => page('references'));
    register(mcp, 'kendo_upload_from_url', 'Import public HTTPS PNG, JPEG or WebP links into Magi-2. Pass uploaded[].image to magi2_generate references in the same order.', referenceUrlInput,
      ({ urls }) => importReferenceUrls(urls, async bytes => (await page('reference', bytes)).reference_image));
    register(mcp, 'magi2_generate', 'Queue one 10-second clip with audio. Use image IDs from magi2_upload_image, magi2_list_references, or the Magi-2 Page. Address each image as <Figure 1>, <Figure 2>, etc. Use 540p to preview or 1080p for Preview + Refiner. Poll magi2_job_status with the returned job_id. Do not retry automatically on timeouts.', {
      prompt: z.string().trim().min(1).max(8000),
      resolution: z.enum(['540p', '1080p']).default('1080p'),
      preview_steps: z.number().int().min(1).max(100).default(DEFAULT_PREVIEW_STEPS),
      refiner_steps: z.number().int().min(1).max(20).default(DEFAULT_REFINER_STEPS).describe('Used only for 1080p'),
      seed: z.number().int().min(0).max(0xffffffff).optional(),
      encoder: z.enum(['cpu', 'gpu (low RAM)']).default('cpu'),
      references: z.array(z.object({
        image: z.string().regex(/^magi2-reference\/[0-9a-f]{32}\.png$/),
        role: z.enum(['general', 'subject', 'location', 'first_frame']).default('general'),
      })).max(10).optional(),
    }, args => page('generate', args));
    register(mcp, 'magi2_job_status', 'Check a job and return its video link when the MP4 is ready.', {
      job_id: z.uuid(),
    }, async ({ job_id }) => {
      const result = await page('jobs/' + job_id);
      if (result.video?.url) result.video.url = publicPage + result.video.url;
      return result;
    });
    const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
    res.on('close', () => mcp.close().catch(() => {}));
    try {
      await mcp.connect(transport);
      await transport.handleRequest(req, res);
    } catch {
      if (!res.headersSent) sendJSON(res, 500, { error: 'Magi-2 MCP request failed' });
    }
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const root = process.env.MAGI2_WORKSPACE || '/workspace/magi2';
  const code = readFileSync(root + '/mcp-code', 'ascii').trim();
  if (!/^[0-9a-f]{48}$/.test(code)) throw new Error('Magi-2 MCP code is invalid');
  const port = Number(process.env.MAGI2_MCP_PORT || 3001);
  const pageBase = 'http://127.0.0.1:' + (process.env.KENDO_PAGE_PORT || 3000);
  const pod = process.env.RUNPOD_POD_ID;
  const publicPage = pod ? `https://${pod}-3000.proxy.runpod.net` : pageBase;
  createMagiMcp({ code, pageBase, publicPage }).listen(port, '0.0.0.0', () => {
    console.log('Magi-2 MCP listening on port ' + port);
  });
}
