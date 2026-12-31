# Kendo Minimax h3 v5.1.1 on Vast.ai

[Open the public template](https://cloud.vast.ai/?template_id=0c0106a1499dce4a10daa7a687aee3c0) · ID 861238 · Kendo Minimax h3 v5.1.1

| Version | Template | Image tag | Digest |
|---|---|---|---|
| v5.1.1 (recommended) | [861238](https://cloud.vast.ai/?template_id=0c0106a1499dce4a10daa7a687aee3c0) | `vast-v5.1.9-mcp-2` | `sha256:9cd0ee44...3d49` |
| v5.1 (older links) | [859972](https://cloud.vast.ai/?template_id=44502d82ad2d30fddc433a9916ef9009), [849506](https://cloud.vast.ai/?template_id=2fd1e90c9540d2cc673d2f30565bd14e) | `vast-v5.1.9-mcp-2`, `vast-v5.1.9-mcp-1` | both tags now `sha256:9cd0ee44...3d49` |

Vast template edits always create a new hash. On 31 Dec 2026 the
`vast-v5.1.9-mcp-1` tag was moved to the DNS recovery image so the old link
also receives the fix. Its previous image is kept as
`vast-v5.1.9-mcp-1-prev` (`sha256:0acc8e8dbad868b2ba404076384378e5641c2aa09aa92915e1438797588dec6b`).
Use `.github/workflows/retag-vast-v51.yml` to repoint or roll back a tag.
Publish later fixes as v5.1.2, v5.1.3 and so on with a new image tag.

Share the template URL. The MCP URL printed by a running instance is a
private credential. Anyone who has it can access that instance's media,
change generation settings and queue work.

## Connect from Claude

1. Select Docker Entrypoint with 120 GB disk. The filter targets one sm_120
   GPU, amd64, at least 30,000 MB VRAM, 60,000 MB system RAM and CUDA 13
   driver support. Choose RTX PRO 6000 for more VRAM on large jobs.
2. Open **Instances → Logs** and find the latest **[Kendo] MCP URL:**.
   Paste the entire HTTPS URL including its private path into a Claude
   custom connector. No CLI or Kendo dashboard is required.
3. Ask Claude to call `kendo_v5_status`. A working connector can report
   progress while the nine files (53.8 GB) download. Check generation_ready
   before generation or upscale_ready for standalone video upscaling.
4. Use `kendo_v5_get_settings` to inspect defaults and
   `kendo_v5_set_settings` to change selected fields. For example:

   ```json
   {"steps": 20, "duration": 5, "megapixels": "0.7", "ratio": "9:16", "seed": null}
   ```

   The defaults apply to all clients on this instance. A single generation
   may override them without saving. `kendo_v5_reset_settings` restores
   10 steps, 5 seconds, 0.7 MP, 9:16 and random seed.
5. Generation needs a prompt and at least one reference. Use the local
   upload tool or import an image from a public HTTPS URL. For standalone
   upscale, use `kendo_v5_create_upscale_upload` and `kendo_v5_upscale`.
   Temporary upload forms remain available to clients without file access.

## Operations

The gateway exposes MCP, temporary upload links, a random instance probe and
keyed downloads. The workflow API and ComfyUI listen on loopback. The
connector checks the public gateway proof and MCP tools/list before printing
a link. The host needs outbound access to Cloudflare and Hugging Face.
If the tunnel fails repeatedly, it is replaced independently of ComfyUI.
Copy the newest URL again after a tunnel change or restart. Pending upload
links are lost when the connector restarts.

If the log says `DNS pending`, the connector keeps testing the same tunnel
for about three minutes before reconnecting. When system DNS fails, it
queries Cloudflare and Google over HTTPS for the hostname alone. It still
checks the TLS certificate, instance proof and required MCP tools before
printing the private link. If the log keeps cycling, check the host's
outbound DNS and Cloudflare connectivity. A blocked tunnel still needs a
working network path.

The default Quick Tunnel needs no credentials. For an optional dedicated
Cloudflare Tunnel, point its published hostname to `http://127.0.0.1:13000`.
Set `KENDO_MCP_HOSTNAME` (bare hostname) and `KENDO_CF_TUNNEL_TOKEN` privately
on that instance only. Keep the token out of the public template. Use one
tunnel per instance and copy the current private path from its logs.

Settings, model files and outputs live under `/workspace/kendo-v5`.
Manage billing and the instance in Vast.ai. Export clips before destruction.
An older instance retains its original image. Launch the updated template
for the MCP-only version.

## Release

- [Image build and smoke tests](https://github.com/mamypoko2008/kendo-comfyui-h3/actions/runs/52712621371)
- Image `ghcr.io/mamypoko2008/kendo-comfyui-h3:vast-v5.1.9-mcp-2`
- Digest `sha256:9cd0ee44e4c44b280988329d8bac22b8e9168f404ee6662f83da9675782a3d49`

The build tests local gateway routes and MCP settings, status, uploads and
download links. Live Cloudflare, Claude and GPU inference require a running
instance. The payload is in `vast-v51-template.json`.
