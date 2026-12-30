#!/usr/bin/env bash
# CI only. All installer, mount and reboot operations run inside a disposable VM.
set -euo pipefail
[[ ${RUNNER_ENVIRONMENT:-} == github-hosted && ${GITHUB_ACTIONS:-} == true ]] || exit 2
[[ $GITHUB_SHA =~ ^[a-f0-9]{40}$ && $GITHUB_REPOSITORY =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || exit 2
app=${MB_GUEST_APP:-}
[[ -z $app || $app =~ ^[a-z0-9][a-z0-9_-]*$ ]] || exit 2
packages=(qemu-system-x86 qemu-utils cloud-image-utils ubuntu-keyring acl)
if [[ -z $app ]]; then packages+=(ffmpeg); fi
sudo apt-get -qq update
sudo apt-get -qq -y --no-install-recommends install "${packages[@]}"
src=$PWD
work=$(mktemp -d)
cd "$work"
cleanup() {
    local status=$?
    if [[ -n ${vm:-} ]]; then
        if (( status != 0 )); then
            # These containers exist only inside the VM. Keep secrets and logs out of CI.
            guest 'sudo -n docker ps -a --format "{{.Names}} {{.Status}}"' || true
        fi
        kill "$vm" 2>/dev/null || true
        wait "$vm" 2>/dev/null || true
    fi
    rm -rf -- "$work"
}
trap cleanup EXIT
base=https://cloud-images.ubuntu.com/releases/noble/release
img=ubuntu-24.04-server-cloudimg-amd64.img
for file in SHA256SUMS SHA256SUMS.gpg "$img"; do
    curl -fLsS --retry 4 -O "$base/$file"
done
gpgv --keyring /usr/share/keyrings/ubuntu-cloudimage-keyring.gpg SHA256SUMS.gpg SHA256SUMS
grep -F "$img" SHA256SUMS | sha256sum -c --ignore-missing -
memory=5120
disk=20G
if [[ -n $app ]]; then
    # Room for the photo library, ML worker, database and offline backup.
    memory=8192
    disk=30G
fi
qemu-img resize "$img" "$disk"
media=()
if [[ -z $app ]]; then
    truncate -s 512M media.raw
    mkfs.ext4 -q -L MBTEST media.raw
    media=(-drive file=media.raw,format=raw,if=virtio)
    ffmpeg -v error -f lavfi -i color=c=blue:s=320x180:r=25:d=2 -an -c:v libx264 \
        -preset ultrafast -pix_fmt yuv420p -movflags +faststart fixture.mp4
fi
ssh-keygen -q -t ed25519 -N '' -f guest
cat >user-data <<CLOUD
#cloud-config
users:
  - name: ubuntu
    lock_passwd: true
    shell: /bin/bash
    groups: [sudo]
    sudo: ALL=(ALL) NOPASSWD:ALL
    ssh_authorized_keys:
      - $(cat guest.pub)
ssh_pwauth: false
package_update: false
package_upgrade: false
CLOUD
echo 'instance-id: mediabox-web-test' > meta-data
cloud-localds seed.img user-data meta-data
accel=(-accel tcg,thread=multi -cpu max)
if [[ -c /dev/kvm ]]; then
    sudo setfacl -m "u:$USER:rw" /dev/kvm
    accel=(-enable-kvm -cpu host)
fi
echo "Virtual machine acceleration: ${accel[*]}"
qemu-system-x86_64 "${accel[@]}" -smp 3 -m "$memory" -display none -serial file:boot.log \
    -netdev user,id=nat,hostfwd=tcp:127.0.0.1:2222-:22,hostfwd=tcp:127.0.0.1:18096-:8096 \
    -device virtio-net-pci,netdev=nat -drive "file=$img,if=virtio,format=qcow2" \
    -drive file=seed.img,format=raw,if=virtio "${media[@]}" &
vm=$!
guest() {
    ssh -p 2222 -i guest -o BatchMode=yes -o StrictHostKeyChecking=accept-new \
        -o UserKnownHostsFile="$work/known_hosts" -o ConnectTimeout=5 ubuntu@127.0.0.1 "$@"
}
wait_guest() {
    local old=${1:-} current
    for i in {1..100}; do
        if current=$(guest 'cat /proc/sys/kernel/random/boot_id' 2>/dev/null) && [[ -n $current && $current != "$old" ]]; then
            guest cloud-init status --wait
            return
        fi
        sleep 3
    done
    tail -n 20 boot.log
    exit 1
}
reboot_guest() {
    local old
    old=$(guest cat /proc/sys/kernel/random/boot_id)
    guest 'sudo systemctl reboot' || true
    wait_guest "$old"
}
check_stage() {
    echo "Checking web manager ($1)"
    guest "python3 -u - $1" < "$src/tests/web_guest.py"
    if [[ $1 != missing ]]; then
        guest 'cat .ci-playback' | python3 "$src/tests/fresh_client.py"
    fi
}

wait_guest
guest 'set -eu
    . /etc/os-release
    test "$ID:$VERSION_ID" = ubuntu:24.04
    if command -v docker || test -d ~/mediabox-web; then exit 1; fi
    echo "Verified a clean Ubuntu guest without Docker"'
if [[ $app == release ]]; then
    [[ ${MB_GUEST_PRODUCTION:-0} =~ ^[01]$ ]] || exit 2
    tar -C "$src" --exclude=.git --exclude=__pycache__ -cf - . | guest 'mkdir src && tar -C src -xf -'
    guest "cd src && GITHUB_REPOSITORY=$GITHUB_REPOSITORY GITHUB_SHA=$GITHUB_SHA MB_GUEST_PRODUCTION=${MB_GUEST_PRODUCTION:-0} bash tests/release_smoke.sh"
    exit 0
fi
options=
if [[ -z $app ]]; then
    guest 'set -eu
        sudo mkdir -p /mnt/media-test
        echo "LABEL=MBTEST /mnt/media-test ext4 defaults 0 2" | sudo tee -a /etc/fstab
        sudo mount /mnt/media-test
        mountpoint -q /mnt/media-test
        sudo chown ubuntu:ubuntu /mnt/media-test
        mkdir /mnt/media-test/{Movies,TVShows,MP3}
        echo "keep media" >/mnt/media-test/Movies/existing.txt'
    guest 'cat > "/mnt/media-test/Movies/Mediabox Fixture (2026).mp4"' <fixture.mp4
    guest 'python3 -u - fixture' < "$src/tests/web_guest.py"
    options='--storage /mnt/media-test --legacy /home/ubuntu/old-media'
fi
guest "curl -fsSL --retry 4 https://raw.githubusercontent.com/$GITHUB_REPOSITORY/$GITHUB_SHA/install.sh -o install.sh"
if [[ $app == replacement-source || $app == replacement-target ]]; then
    # Never upload fixtures or recovery keys. The runner only keeps them between two VM boots.
    [[ -d ${MB_TRANSFER:?} && $MB_TRANSFER == "$RUNNER_TEMP"/mediabox-* ]]
    guest 'sudo apt-get -qq -o Acquire::Retries=3 update && sudo apt-get -qq -o Acquire::Retries=3 -y install mergerfs'
    tar -C "$src/tests" --exclude=__pycache__ -cf - web_guest.py replacement_guest.py | guest 'tar -xf -'
    guest 'umask 077; cat > .recovery-test-key' < "$MB_TRANSFER/key"
    if [[ $app == replacement-target ]]; then
        guest 'tar -xf -' < "$MB_TRANSFER/backup.tar"
    fi
    guest "MB_FRESH_GUEST=1 MB_REPOSITORY=$GITHUB_REPOSITORY GITHUB_SHA=$GITHUB_SHA python3 -u replacement_guest.py ${app#replacement-}"
    if [[ $app == replacement-source ]]; then
        guest 'tar -cf - vault expected' > "$MB_TRANSFER/backup.tar"
    fi
    exit 0
fi
# Avoid logging the one-time code. Do not add the Ubuntu account to the Docker group.
guest "set -o pipefail; MB_REPOSITORY=$GITHUB_REPOSITORY bash install.sh --accept-host-setup $options --revision $GITHUB_SHA | sed '/^One-use pairing code/,\$d'"
if [[ $app == guided-* ]]; then
    tar -C "$src" --exclude=__pycache__ -cf - lib modules compose.base.yml tests/{guided_smoke,catalog_smoke,web_guest}.py |
        guest 'mkdir src && tar -C src -xf -'
    guest "cd src && MB_FRESH_GUEST=1 python3 -u tests/guided_smoke.py '$app'"
    exit 0
fi
if [[ -n $app ]]; then
    smoke=tests/catalog_smoke.py
    if [[ $app == gluetun || $app == tailscale ]]; then smoke=tests/network_smoke.py; fi
    tar -C "$src" --exclude=__pycache__ -cf - lib modules compose.base.yml tests/web_guest.py tests/vpn_smoke.py "$smoke" |
        guest 'mkdir src && tar -C src -xf -'
    if [[ $app == gluetun || $app == *vpn ]]; then
        guest 'test -c /dev/net/tun || sudo -n modprobe tun'
    fi
    if [[ $smoke == tests/network_smoke.py || $app == *vpn ]]; then
        extra=
        if [[ $app == *vpn ]]; then extra=--guest; fi
        # Limit socket access to this test process on the disposable guest.
        guest "cd src && sudo -n setpriv --reuid=ubuntu --regid=ubuntu --groups=docker env HOME=/home/ubuntu MB_FRESH_GUEST=1 python3 -u $smoke '$app' $extra"
    else
        guest "cd src && MB_FRESH_GUEST=1 python3 -u $smoke '$app' --guest"
    fi
    exit 0
fi
check_stage install
reboot_guest
check_stage reboot

# A deliberately unmounted volume must never be replaced by empty local folders.
guest 'sudo sed -i "/^LABEL=MBTEST /s/ext4 defaults/ext4 noauto/" /etc/fstab'
reboot_guest
check_stage missing
guest 'sudo sed -i "/^LABEL=MBTEST /s/ext4 noauto/ext4 defaults/" /etc/fstab'
reboot_guest
check_stage recovered
