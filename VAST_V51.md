# Kendo Minimax h3 v5.1 on Vast.ai

[Open the public template](https://cloud.vast.ai/?template_id=2fd1e90c9540d2cc673d2f30565bd14e) · ID 849506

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

Settings, model files and outputs live under `/workspace/kendo-v5`.
Manage billing and the instance in Vast.ai. Export clips before destruction.
An older instance retains its original image. Launch the updated template
for the MCP-only version.

## Release

- [Image build and smoke tests](https://github.com/mamypoko2008/kendo-comfyui-h3/actions/runs/51088506048)
- Image `ghcr.io/mamypoko2008/kendo-comfyui-h3:vast-v5.1.9-mcp-1`
- Digest `sha256:0acc8e8dbad868b2ba404076384378e5641c2aa09aa92915e1438797588dec6b`

The build tests local gateway routes and MCP settings, status, uploads and
download links. Live Cloudflare, Claude and GPU inference require a running
instance. The payload is in `vast-v51-template.json`.
