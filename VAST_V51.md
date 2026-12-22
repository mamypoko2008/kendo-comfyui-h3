# Kendo Minimax h3 v5.1 on Vast.ai

Use the private template from My Templates. Keep **Docker Entrypoint** selected.
Recommended storage is 120 GB. Host filters target amd64, one Blackwell sm_120
GPU with at least 30,000 MB VRAM, 60,000 MB system RAM and CUDA 13 driver
support. Choose RTX PRO 6000 for more headroom on long, high-resolution jobs.

## Open your workspace

1. In Vast.ai, open **Instances → Logs** and find **[Kendo] Private Page**.
   Follow the complete HTTPS link including `/open/...`. The link signs in
   this browser with a secure cookie. Keep logs and access links private.
2. Wait for ComfyUI to start and all nine model downloads to finish (53.8 GB).
   Assets, partial downloads, output and download.log live under
   `/workspace/kendo-v5` on the instance disk. Export clips before destroying
   the instance.
3. Use **ComfyUI ↗** on the Page. Expand **เชื่อมต่อ Claude ด้วย MCP** to
   copy the full Claude connector URL. Both services use temporary HTTPS
   hostnames. After restarting, open the latest Page link from logs and
   update the connector. Old download and upload URLs also expire.
4. Use Vast.ai for instance controls. The RunPod lifecycle tools are disabled.

## Generation and upscaling

The base image is the pinned 10Eros V5.1.9 release with Turbo LoRA, SageAttention
GPU probe and shared Page/MCP queue. Choose 8, 10 (default), 20 or 40 steps and
0.4, 0.7, 1, 1.2, 1.5 or 2 MP. For a first test, use 5 seconds at 0.7 MP.
The upload tools support local references and standalone MP4 upscale via
Kandinsky Video SR 2x. A client without local file access can provide the
temporary upload form to the user.

## Connectivity

Page, ComfyUI and MCP bind to loopback. Two outbound Cloudflare Quick Tunnels
connect to a local Caddy gateway. Page and ComfyUI have separate browser
cookies. MCP uses a private random path and JSON responses. No raw ports
need publishing. The host needs outbound access to Cloudflare (including
TCP 7844), Hugging Face and its download servers. If a tunnel cannot start,
check instance logs and host networking. Quick Tunnels are temporary and
have no uptime guarantee.

## Build

Run the Vast V5.1 GitHub workflow with a new image tag for each release.
The build starts real Page and MCP processes behind Caddy with test origins.
It checks browser login redirects, unauthorized requests, connector discovery,
tool listing, reference and upscale upload links and video link construction.
The test does not rent hardware, open public tunnels or run GPU inference.
The template payload is in `vast-v51-template.json`.

## Published template

- [Private Vast template 849472](https://cloud.vast.ai/?template_id=68f272c350d161978106e6b3c90b4cce)
- [Image build and tests](https://github.com/mamypoko2008/kendo-comfyui-h3/actions/runs/51082781959)
- Image `ghcr.io/mamypoko2008/kendo-comfyui-h3:vast-v5.1.9-1`
- Digest `sha256:fc158576ab37b0e1e7d431c38cb167e49a50dadf7f911a7ce001db1b71a8d704`
