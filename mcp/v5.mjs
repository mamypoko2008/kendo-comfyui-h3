import { timingSafeEqual } from 'node:crypto';
import { createServer } from 'node:http';
import { pathToFileURL } from 'node:url';
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { z } from 'zod';

export function createV5Mcp(code, page, origin) {
  const path = Buffer.from('/mcp/' + code);
  async function request(route, data) {
    const response = await fetch(page + '/api/v5/' + route, {
      signal: AbortSignal.timeout(35000),
      ...(data && { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Kendo-V5': '1' }, body: JSON.stringify(data) }),
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.error || 'Kendo V5 request failed');
    for (const item of result.videos || []) item.url = origin + item.url;
    return result;
  }
  return createServer(async (req, res) => {
    if (req.url === '/healthz' && req.method === 'GET') return res.end('ok');
    const incoming = Buffer.from(req.url || '');
    if (incoming.length !== path.length || !timingSafeEqual(incoming, path)) { res.writeHead(404).end(); return; }
    if (req.method !== 'POST') { res.writeHead(405, { Allow: 'POST' }).end(); return; }
    const server = new McpServer({ name: 'Kendo H3 V5', version: '5.0.0-beta.1' });
    function tool(name, description, inputSchema, handle) {
      server.registerTool(name, { description, inputSchema }, async params => {
        try {
          const output = await handle(params);
          return { content: [{ type: 'text', text: JSON.stringify(output) }], structuredContent: output };
        } catch (error) {
          return { content: [{ type: 'text', text: error.message }], isError: true };
        }
      });
    }
    const seed = z.number().int().min(0).max(0xffffffff).optional();
    tool('kendo_v5_status', 'Check model downloads and the ComfyUI queue.', {}, () => request('status'));
    tool('kendo_v5_list_videos', 'List draft and upscaled clips with URLs.', {}, () => request('files'));
    tool('kendo_v5_generate', 'Queue an H3 draft. Copy image IDs from the Page. 044 uses 10Eros Ref2VA, 8 steps by default, and multiple refs. 045 uses 7 steps by default and exactly one opening image; the image controls its aspect ratio.', {
      prompt: z.string().trim().min(1).max(8000),
      images: z.array(z.string().regex(/^magi2-reference\/[a-f0-9]{32}\.png$/)).min(1).max(9),
      preset: z.enum(['044', '045']).default('044'),
      duration: z.number().min(5).max(15).default(5),
      megapixels: z.enum(['0.4', '0.7', '1']).default('1'),
      ratio: z.enum(['9:16', '16:9', '1:1']).default('9:16'),
      steps: z.number().int().min(1).max(30).optional(),
      seed,
    }, params => request('generate', params));
    tool('kendo_v5_upscale', 'Queue Kandinsky Video SR 2x on a saved draft. Keeps its soundtrack. Use the source name from kendo_v5_list_videos.', {
      source: z.string().regex(/^Draft_[a-f0-9]{16}_\d+_?\.mp4$/), seed,
    }, params => request('upscale', params));
    tool('kendo_v5_job_status', 'Get state and output clips for a submitted draft or upscale job.', {job_id: z.uuid()},
      ({ job_id }) => request('jobs/' + job_id));
    const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
    res.on('close', () => server.close().catch(() => {}));
    try {
      await server.connect(transport);
      await transport.handleRequest(req, res);
    } catch {
      if (!res.headersSent) res.writeHead(500).end();
    }
  });
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const code = process.env.KENDO_V5_MCP_CODE;
  if (!/^[a-f0-9]{48}$/.test(code || '')) throw Error('Kendo V5 MCP code is missing');
  const pagePort = process.env.KENDO_PAGE_PORT || 3000;
  const port = Number(process.env.KENDO_MCP_PORT || 3001);
  const page = 'http://127.0.0.1:' + pagePort;
  const origin = process.env.RUNPOD_POD_ID ? `https://${process.env.RUNPOD_POD_ID}-${pagePort}.proxy.runpod.net` : page;
  createV5Mcp(code, page, origin).listen(port, '0.0.0.0', () => console.log('Kendo H3 V5 MCP ready'));
}
