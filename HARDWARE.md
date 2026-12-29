# Video acceleration on Ubuntu

Software encoding is the default. Direct play usually needs no encoder. Enable acceleration if clients frequently need a different resolution or codec. Mediabox passes devices through to Plex or Jellyfin without installing drivers or a background monitor. Existing Emby settings are unchanged.

## Set up and verify

1. Install the hardware drivers on the host. In Mediabox, open Settings and choose a detected GPU, or run a command below. Review and approve the changes. Use one of these examples on an installed Plex or Jellyfin system.
2. In Jellyfin, open the dashboard playback settings, select VA-API or NVIDIA NVENC and enable only supported codecs. In Plex, enable hardware acceleration under Settings → Transcoder with an eligible Plex Pass account.
3. Run the encoder test. Then play a known file on a client and force a lower bitrate. Confirm hardware transcoding in the player's activity or transcoding logs. Direct play cannot validate transcoding.

```bash
./mediabox.sh settings --gpu intel
./mediabox.sh settings --gpu amd
./mediabox.sh settings --gpu nvidia
```

| Command | Purpose |
| --- | --- |
| `./mediabox.sh gpu-test` | Test the configured encoder for each installed Plex or Jellyfin server |
| `./mediabox.sh gpu-test --gpu none` | Run a software comparison without changing settings |
| `./mediabox.sh gpu-test --gpu amd` | Check only players configured for AMD. Use `intel` or `nvidia` to check the other vendors |
| `./mediabox.sh settings --gpu none` | Return to software. Also deselect acceleration in player settings |

The diagnostic runs a short, silent 320 × 192 synthetic encode inside each running server container. The GPU test requests H.264 explicitly. The software control uses libx264 for Jellyfin and bundled MJPEG for Plex. It sends raw frames through standard input and checks the encoded output in memory. No files in your library are opened. A pass confirms that the tested encoder ran. GPU decoding, 4K, HDR tone mapping, subtitle rendering, player preferences and concurrent load still require testing on the intended machine and playback clients.

## Choosing a device

- **Intel or AMD** uses VA-API. Mediabox matches the vendor to a Linux DRM render node, normally `/dev/dri/renderD128`, and adds its group inside the container. With multiple devices from one vendor, it uses the first matching render node. Use the path shown by the test in Jellyfin. Intel Quick Sync is another Jellyfin option, but the built-in diagnostic measures the VA-API path. For AMD on Linux choose Jellyfin for documented support. Plex lists Intel and NVIDIA as Linux acceleration engines. AMD passthrough in Plex is experimental.
- **NVIDIA** uses NVENC. Install a supported NVIDIA driver and configure the NVIDIA Container Toolkit for the local Docker engine. A detected GPU does not guarantee that the model supports hardware encoding. The NVIDIA reservation exposes all available NVIDIA GPUs to the selected player.
- **If detection fails**, check the host drivers, the render node's group and `docker info` on the same host. A missing GPU or an unavailable NVIDIA runtime stops setup before the current stack is paused. A failed diagnostic leaves settings unchanged. Keep software mode if the player cannot use the hardware.

## Upstream references

- [Jellyfin for Intel](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/intel/)
- [Jellyfin for AMD](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/amd/)
- [Jellyfin for NVIDIA](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/nvidia/)
- [Plex hardware-accelerated streaming](https://support.plex.tv/articles/115002178853-using-hardware-accelerated-streaming/)
- [Plex Docker image](https://github.com/plexinc/pms-docker/)
