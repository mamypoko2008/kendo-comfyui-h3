"""Download the pinned ComfyUI-layout files, retaining interrupted transfers."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
import shutil
import subprocess

from magi2_manifest import FILES, MODELS, ROOT, file_size, progress


def download(spec):
    name, url, expected = spec
    target = MODELS / name
    if file_size(target) == expected:
        print(f"[Magi-2] Reusing {name}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    subprocess.run([
        "aria2c", "--continue=true", "--auto-file-renaming=false",
        "--file-allocation=none", "--max-tries=8", "--retry-wait=5",
        "--connect-timeout=30", "--timeout=60", "--max-connection-per-server=4",
        "--split=4", "--min-split-size=32M", "--summary-interval=15",
        "--dir", str(target.parent), "--out", partial.name, url,
    ], check=True)
    if file_size(partial) != expected:
        raise RuntimeError(f"Unexpected file size for {name}")
    partial.replace(target)
    print(f"[Magi-2] Ready {name}")


def main():
    MODELS.mkdir(parents=True, exist_ok=True)
    with (ROOT / "download.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        error_path = ROOT / "download-error.txt"
        error_path.unlink(missing_ok=True)
        try:
            state = progress()
            needed = state["total_bytes"] - state["downloaded_bytes"]
            if needed and shutil.disk_usage(MODELS).free < needed + 12 * 1024**3:
                raise RuntimeError(f"พื้นที่ไม่พอสำหรับไฟล์ที่เหลือ {needed / 1e9:.1f} GB และพื้นที่สำรอง 12 GiB")
            with ThreadPoolExecutor(max_workers=3) as pool:
                list(pool.map(download, FILES))
        except Exception as error:
            error_path.write_text(str(error), encoding="utf-8")
            raise


if __name__ == "__main__":
    main()
