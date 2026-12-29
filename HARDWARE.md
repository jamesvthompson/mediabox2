# Optional video acceleration on Ubuntu

Open **Stacks** and select the catalog stack that runs your player. The encoder controls appear for Jellyfin and Plex. Projects registered through **Advanced → Use Docker Compose** keep device mappings in their own Compose files.

Start with **Software only**. Direct play usually needs no encoder. If a client often needs a different codec or resolution, Mediabox can pass a GPU to Jellyfin and Plex. One selection applies to both players within that catalog stack. Emby uses its own settings.

## Choose a device

Install the host drivers before setting up the manager. If you add a GPU or change drivers later, rerun the [installer](README.md) to refresh device visibility.

| Hardware acceleration | Requirements and diagnostic |
| --- | --- |
| Intel Quick Sync | The built-in test uses H.264 through VA-API. Jellyfin can also use Quick Sync, which requires a separate playback check. |
| AMD | The test uses H.264 through VA-API. Prefer Jellyfin for AMD on Linux. Treat Plex AMD passthrough as experimental. |
| NVIDIA | Install a compatible driver and configure the NVIDIA Container Toolkit for the local Docker engine. The player receives all available NVIDIA GPUs. The diagnostic uses H.264 through NVENC. Check your GPU’s encoding support. |
| Software only | The test uses libx264 in Jellyfin and bundled MJPEG in Plex. |

For Intel and AMD, Mediabox matches the vendor to the first available Linux DRM render node with a non-root group, typically `/dev/dri/renderD128`. It adds that group inside the player container.

## Enable and verify

1. During setup, choose **Playback → Hardware acceleration** on the storage step. After installation, open **Settings → Server settings** from **Your apps** and select **Playback → Hardware acceleration**, then **Review changes → Apply changes**.
2. Start each installed Jellyfin and Plex server. Choose **Maintenance → Test encoder** and open the task in **Task history**. Check the result for each player and note the render path for Intel or AMD.
3. In Jellyfin’s dashboard playback settings, choose VA-API with the reported path or NVIDIA NVENC. Enable only supported codecs. In Plex, enable hardware acceleration under **Settings → Transcoder** with an eligible Plex Pass account.
4. Play a known title from a second device and force a lower bitrate. Check the player’s activity or transcoding logs for hardware use. A direct-play session skips the encoder.

The test sends 12 silent, synthetic 320 × 192 frames through the configured encoder in each player container and checks the output in memory. It opens no library files. Verify decoding, 4K, HDR tone mapping, subtitles and concurrent streams with your own hardware and clients.

## If a test fails

Check host drivers, render-node permissions and Docker runtime availability. A missing device or NVIDIA runtime blocks deployment before apps pause. The diagnostic leaves preferences unchanged. To return to CPU encoding, select **Software only**, review and apply the change, then disable hardware acceleration in the player. Run **Test encoder** again to check the software path.

## Upstream references

- [Jellyfin for Intel](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/intel/)
- [Jellyfin for AMD](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/amd/)
- [Jellyfin for NVIDIA](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/nvidia/)
- [Plex hardware-accelerated streaming](https://support.plex.tv/articles/115002178853-using-hardware-accelerated-streaming/)
- [Plex Docker image](https://github.com/plexinc/pms-docker/)
