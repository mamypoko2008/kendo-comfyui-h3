# KENDO MiniMax H3 — RunPod Custom Image

One-click RunPod image for MiniMax H3 on RTX 5090 and RTX PRO 6000 Blackwell.

## Releases

| Line | Files | Notes |
|---|---|---|
| v1 | `Dockerfile`, `web/index.html`, `scripts/entrypoint.sh` | Original image; see below |
| v2 (stable) | `Dockerfile.v2`, `web/v2.*`, `scripts/*_v2*`, [RELEASE_V2.md](RELEASE_V2.md) | Ref2VA Turbo studio |
| v3 beta | `Dockerfile.v3-beta`, `web/v3-beta.*`, `mcp/`, [RELEASE_V3_BETA.md](RELEASE_V3_BETA.md) | v2 clone + in-Pod Claude MCP server on port 3001; student guide in [CLAUDE_CONNECT_TH.md](CLAUDE_CONNECT_TH.md) |
| Kendo-Seedance 2.5+Qwen (v3.1) | `Dockerfile.studio`, `web/seedance25.*`, [STUDIO.md](STUDIO.md) | [RunPod template](https://console.runpod.io/hub/template/9k0w23cmt8): Seedance 2.0/2.5 through KIE; Qwen image generation paused in studio.2; ComfyUI and KIE share one MCP |
| Magi-2 V.1 | `Dockerfile.magi2`, `runpod-magi2.json`, `web/magi2/` | MAGI-2 Preview NVFP4 with a 1080p Refiner and a Thai web page |

Each line has its own GitHub Actions workflow triggered by its tag pattern
(`v2.*`, `v3.*-beta.*`) and its own RunPod template JSON. Change one line at a time.

### Magi-2 V.1 on RunPod

The private template **Magi-2 V.1** (`4qoaezgc5r`) is in [RunPod Templates](https://console.runpod.io/user/templates). Image: `ghcr.io/mamypoko2008/kendo-comfyui-h3:magi-2-v1.5`. The [base container build](https://github.com/mamypoko2008/kendo-comfyui-h3/actions/runs/47138788902) verifies node registration in ComfyUI on CPU.

Choose one RTX PRO 6000 Blackwell with 96 GB VRAM. Open port 3000 for the generation page or 8188 for ComfyUI. The page offers 540p (896 × 512) and 1080p + Refiner (1920 × 1088). The page and MCP default to 1080p with 100 Preview steps and 5 Refiner steps, matching [Sand AI's base checkpoint settings](https://github.com/SandAI-org/MAGI-2-preview#checkpoints). Both presets generate 10-second clips with audio, following [comfyui-magi2-native](https://github.com/Colnb83/comfyui-magi2-native#model-workflow).

Attach up to 10 stills for either preset. Each still has its own `<Figure N>` tag. Assign a subject, location, or opening-frame role to add the matching prompt instruction. Multiple stills are letterboxed individually at 512×512 for two to four references and 320×320 for five to ten, to limit extra GPU memory. The preview model consumes the image conditioning. The 1080p refiner receives the preview latent and the same text conditioning, and the output keeps the preview audio.

Open **เชื่อมต่อ Claude ด้วย MCP** on the page and copy the private connector URL. The MCP service uses port 3001 and exposes `magi2_status`, `magi2_generate` and `magi2_job_status`. Its access code is saved on the Pod volume at `/workspace/magi2/mcp-code`.

Choosing files on the Page uploads them immediately. The MCP tool `kendo_upload_from_url` imports PNG, JPEG and WebP from public HTTPS image links (up to 12 MB per file), and `magi2_list_references` finds images already on the Pod. Pass the image IDs in the `references` argument of `magi2_generate`. [Send-Magi2Image.ps1](scripts/Send-Magi2Image.ps1) is available for direct Windows uploads outside the browser.

The first launch downloads about 148.6 GB of model files to `/workspace/magi2/models`. The template reserves a 250 GB volume for weights and clips. The default CPU text encoder needs about 64 GB of free RAM. On hosts with less RAM, select **GPU** under **ตั้งค่าเพิ่มเติม**. ComfyUI's editable workflow is available under **Magi-2 V.1 1080p.json**. Download errors are logged in `/workspace/magi2/download.log`.

## Included

- RunPod ComfyUI CUDA 13 base, pinned to `runpod/comfyui:1.4.4-cuda13.0`
- ComfyUI `v0.33.2`
- ComfyUI-Manager and ComfyUI-KJNodes from the RunPod base image
- ComfyUI-VideoHelperSuite
- ComfyUI-ALLinONE-MinimaxH3
- SageAttention 2.2.0 compiled for Blackwell `sm_120a`
- Parallel, multi-connection, resumable download of the five H3 model files
- Official local MiniMax H3 text-to-video and image-to-video workflows
- Same-origin Page proxy to ComfyUI, avoiding RunPod cross-domain authentication

Models are stored under `/workspace/runpod-slim/ComfyUI/models` and are not
baked into the container image. The first deployment starts ComfyUI immediately
while downloading models in the background. Follow progress with:

```bash
tail -f /workspace/kendo-model-download.log
```

The Page starts immediately and shows model-download progress. Generation stays
disabled until both the five model files and ComfyUI are ready. The marker
`/workspace/.kendo-h3-models-ready` is created after exact-size validation.

## Build and push

Replace `YOUR_DOCKERHUB_USER` with the registry account used by the course:

```bash
docker build --platform linux/amd64 \
  -t YOUR_DOCKERHUB_USER/kendo-comfyui-h3:1.0.0 .

docker push YOUR_DOCKERHUB_USER/kendo-comfyui-h3:1.0.0
```

SageAttention compilation is CPU-heavy and may make the first Docker build
slow. It happens at image-build time, not on student Pods.

Alternatively, push this directory to GitHub and create the tag `v1.0.0`.
The included GitHub Actions workflow publishes:

```text
ghcr.io/YOUR_GITHUB_USER/kendo-comfyui-h3:1.0.0
```

The package must be public, or RunPod must be configured with registry
credentials before it can pull the image.

## RunPod Template settings

| Setting | Value |
|---|---|
| Container image | `ghcr.io/mamypoko2008/kendo-comfyui-h3:v1.1.5` |
| Container disk | 30 GB minimum |
| Volume / network volume | 100 GB minimum, mounted at `/workspace` |
| HTTP ports | `3000,8188,8888` (`Page`, `ComfyUI`, `JupyterLab`) |
| TCP ports | `22` |
| Docker command | Leave empty |
| Sage | `KENDO_ENABLE_SAGE=1` |
| Model download | `KENDO_AUTO_DOWNLOAD_MODELS=1` |
| Wait for models | `KENDO_WAIT_FOR_MODELS=0` |

Use RTX 5090 or RTX PRO 6000 Blackwell. Both expose compute capability 12.0,
which matches the baked SageAttention kernel.

## First-deploy verification

```bash
/workspace/runpod-slim/ComfyUI/.venv-cu128/bin/python - <<'PY'
import torch
import sageattention

print("GPU:", torch.cuda.get_device_name())
print("Capability:", torch.cuda.get_device_capability())
print("Torch:", torch.__version__, "CUDA:", torch.version.cuda)
print("SageAttention:", sageattention.__file__)
PY

curl -fsS http://127.0.0.1:8188/system_stats
```

Run one short H3 generation before publishing the deploy link.

## Operational notes

- Do not run `pkill -f main.py`. The RunPod base entrypoint does not restart an
  unexpectedly exited ComfyUI process; restart the Pod instead.
- Do not use the floating `cuda13.0` base tag for a course release. Update the
  pinned base only after testing a new image tag.
- To disable Sage for diagnostics, set `KENDO_ENABLE_SAGE=0` and remove the
  existing `--use-sage-attention` line from `comfyui_args.txt` on an attached
  volume.
- Model downloads use `.part` files and atomic rename. Undersized existing files
  are preserved with an `.incomplete.<timestamp>` suffix rather than deleted.
- `KENDO_WAIT_FOR_MODELS=0` is the course default. Page, ComfyUI, and management
  services start immediately while models download in the background. Page
  enables generation automatically when the system is ready.
- Set `KENDO_WAIT_FOR_MODELS=1` only for diagnostics that intentionally keep all
  RunPod services in `Initializing` until every model passes validation.
