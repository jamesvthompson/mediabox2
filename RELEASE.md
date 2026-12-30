# Mediabox 1.0.0-beta.1 release checklist

This is a candidate on the development branch. The public release has not been published. Review the [changes](CHANGELOG.md) and keep a separate backup before testing an upgrade.

## Try the candidate

From a reviewed checkout, run `bash install.sh` as a regular user on Ubuntu Server 24.04. For a standalone development build, use the full 40-character commit from the branch you reviewed.

```bash
export MB_REPOSITORY=jamesvthompson/mediabox2
read -r -p 'Reviewed commit ID ' revision
curl -fsSL --retry 4 "https://raw.githubusercontent.com/$MB_REPOSITORY/$revision/install.sh" -o mediabox-install.sh
bash mediabox-install.sh --revision "$revision"
```

Keep the same repository and revision when rerunning the standalone development installer. The regular checkout command uses local source files. The release installer uses the versioned archive unless you specify a different repository or revision.

## Update the manager

Stack updates and manager updates are separate. Schedule a brief manager interruption. Keep the original installation directory, Linux account and local Docker Engine. Add `--dir /path/to/manager` to each command if you changed the location.

1. Review the new checkout and [back up your stacks](BACKUPS.md). Keep a private backup of your manager credentials and settings.
2. Run `bash install.sh --prepare-update` from that checkout. This builds and records both local images while leaving the active manager in place. The first upgrade from an older installation without these controls requires a regular `bash install.sh` run.
3. Refresh **Maintenance**. In **Mediabox manager**, check the revision and choose **Update manager**. The dashboard disconnects briefly. Sign back in and check both the revision and status.
4. Open a stack and confirm app links and settings. Keep the previous images until you have verified the new build.

Only the server operator can stage code. The dashboard accepts the prepared or previous local build. It does not accept URLs or shell commands. A temporary helper uses the local Docker socket to change the two management containers. It waits up to 120 seconds for both health checks. If activation fails, it restores the saved configuration and checks the original services again. Stack jobs wait or return a busy message during the change.

**Roll back manager** returns to the previous image pair while retaining current approvals and credentials. If the dashboard is unreachable, use the installer offline.

```bash
bash install.sh --rollback
```

Keep both image pairs locally. An image prune can remove your rollback option. A manager rollback leaves application images, media, databases and stack settings in place. Check application compatibility separately before returning to older software. Use a regular installation for changes to management mounts, ports or other container settings.

If recovery itself fails, keep `~/mediabox-web/.manager-recovery.json` private. Ensure Docker is running, the old port is available and required disks are mounted. Rerun the installer from the reviewed checkout so it can finish recovery. Inspect the result before retrying an update. Never publish the checkpoint, installation receipts, pairing codes or logs containing credentials.

## Move media safely

1. Approve the old and new roots using `--storage`. Check the physical disks and create a separate, empty destination directory under the new root.
2. Stop every app or stack using either folder. Pause host processes and network shares that can write to them.
3. Run the copy on the server. Keep the terminal open until verification finishes.

```bash
bash install.sh --copy-storage /mnt/old/Movies /mnt/new/Movies
```

The copy checks Docker binds and available space, then reads the original through a read-only mount. It checks every file with SHA-256 on both sides, checks the full directory inventory and preserves file modes and modification times. Use ordinary files and folders on a single filesystem per path. Links, special files, nested mounts and nonempty destinations are rejected. Hard links become separate file copies. Ownership, ACLs and extended attributes are outside this transfer. Avoid using it for application data.

On failure, leave the original paths in place. Review any partial copy and choose a new empty destination before retrying. Nothing is automatically removed.

4. Update each stack's library paths in the dashboard. Review the plan, apply and test playback. Check extra folders, downloads and storage pool members. For custom Compose stacks, edit the project on the server and recreate containers with the new binds.
5. Once no saved stack or Docker container uses the old location, remove the exact approval from the dashboard or the server.

```bash
bash install.sh --remove-storage /mnt/old
```

Removing approval recreates the manager without that bind. Files remain in place. Remove any broader writable parent approval first or remove both together. A warning identifies any remaining read-only legacy or Compose access. Keep the original media until your backups and new library have been verified.

## Before promoting the branch

- Record the reviewed commit. Run `python3 -m unittest discover -s tests`, `python3 -m unittest ovpn.test_check` and all [project workflows](TESTING.md) on that commit. Check the complete catalog, browser flows, user permissions, backups, restore and custom Compose projects.
- Require the **Web manager** fresh Ubuntu guest to pass. It starts without Docker, imports an original-style project, checks playback, reboots, tests disk loss and verifies recovery. Review the legacy import comparison and verify the old files remain intact.
- Require **Manager release rehearsal** to pass. It starts a separate fresh Ubuntu 24.04 guest, retrieves the standalone installer and checks pairing, staged updates, browser and host rollback, credential recovery, storage copy and retirement, and automatic recovery after an unhealthy build. A second test transfers an encrypted snapshot between two clean VMs, rebinds a mergerfs pool and checks that a missing member blocks startup. The workflow has read-only repository access.
- Run all five **Guided stacks** guests, the encrypted restore and the real backup timer. Review the [72-hour observation](TESTING.md) on a persistent test host with actual playback and a sanitized legacy copy. Freeze the reviewed revision and repeat affected checks after any fix.
- Check physical-device features and provider credentials separately where needed. Record remaining limitations alongside the release notes. A skipped, queued or failed job does not establish a passing result.

## Public command after publication

Use the command below only once the reviewed release exists in `mediaboxstack/Mediabox`. The tag must match the version in the installer. Update this command and the release rehearsal together for each release. The rehearsal for the live tag uses the public command with `--accept-host-setup` in its disposable guest. Development runs use a commit-pinned download from the development repository.

```bash
unset MB_REPOSITORY
curl -fsSL --retry 4 https://raw.githubusercontent.com/mediaboxstack/Mediabox/v1.0.0-beta.1/install.sh -o mediabox-install.sh
bash mediabox-install.sh
```

Review the downloaded script before running it. After publishing, verify installation against the public tag before announcing availability. The rehearsal does not publish, push, tag or transfer repositories.
