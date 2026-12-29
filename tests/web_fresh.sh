#!/usr/bin/env bash
# CI only. All installer, mount and reboot operations run inside a disposable VM.
set -euo pipefail
[[ ${RUNNER_ENVIRONMENT:-} == github-hosted && ${GITHUB_ACTIONS:-} == true ]] || exit 2
[[ $GITHUB_SHA =~ ^[a-f0-9]{40}$ && $GITHUB_REPOSITORY =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || exit 2
sudo apt-get -qq update
sudo apt-get -qq -y --no-install-recommends install qemu-system-x86 qemu-utils cloud-image-utils ubuntu-keyring acl ffmpeg
src=$PWD
work=$(mktemp -d)
cd "$work"
cleanup() {
    if [[ -n ${vm:-} ]]; then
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
qemu-img resize "$img" 20G
truncate -s 512M media.raw
mkfs.ext4 -q -L MBTEST media.raw
ffmpeg -v error -f lavfi -i color=c=blue:s=320x180:r=25:d=2 -an -c:v libx264 \
    -preset ultrafast -pix_fmt yuv420p -movflags +faststart fixture.mp4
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
qemu-system-x86_64 "${accel[@]}" -smp 3 -m 5120 -display none -serial file:boot.log \
    -netdev user,id=nat,hostfwd=tcp:127.0.0.1:2222-:22,hostfwd=tcp:127.0.0.1:18096-:8096 \
    -device virtio-net-pci,netdev=nat -drive "file=$img,if=virtio,format=qcow2" \
    -drive file=seed.img,format=raw,if=virtio -drive file=media.raw,format=raw,if=virtio &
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
    echo "Verified a clean Ubuntu guest without Docker"
    sudo mkdir -p /mnt/media-test
    echo "LABEL=MBTEST /mnt/media-test ext4 defaults 0 2" | sudo tee -a /etc/fstab
    sudo mount /mnt/media-test
    mountpoint -q /mnt/media-test
    sudo chown ubuntu:ubuntu /mnt/media-test
    mkdir /mnt/media-test/{Movies,TVShows,MP3}
    echo "keep media" >/mnt/media-test/Movies/existing.txt'
guest 'cat > "/mnt/media-test/Movies/Mediabox Fixture (2026).mp4"' <fixture.mp4
guest "curl -fsSL --retry 4 https://raw.githubusercontent.com/$GITHUB_REPOSITORY/$GITHUB_SHA/install.sh -o install.sh"
# Avoid logging the one-time code. Do not add the Ubuntu account to the Docker group.
guest "set -o pipefail; MB_REPOSITORY=$GITHUB_REPOSITORY bash install.sh --accept-host-setup --storage /mnt/media-test --revision $GITHUB_SHA | sed '/^One-use pairing code/,\$d'"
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
