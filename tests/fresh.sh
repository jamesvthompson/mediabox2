#!/usr/bin/env bash
# Disposable VM only. Never install anything on a user's real host.
set -euo pipefail
[[ ${RUNNER_ENVIRONMENT:-} == github-hosted && ${GITHUB_ACTIONS:-} == true ]] || exit 2
[[ $GITHUB_SHA =~ ^[a-f0-9]{40}$ ]] || exit 2
sudo apt-get -qq update
sudo apt-get -qq -y --no-install-recommends install qemu-system-x86 qemu-utils cloud-image-utils ubuntu-keyring acl
base=https://cloud-images.ubuntu.com/releases/noble/release
img=ubuntu-24.04-server-cloudimg-amd64.img
cd "$(mktemp -d)"
for file in SHA256SUMS SHA256SUMS.gpg "$img"; do
    curl -fLsS --retry 4 -O "$base/$file"
done
gpgv --keyring /usr/share/keyrings/ubuntu-cloudimage-keyring.gpg SHA256SUMS.gpg SHA256SUMS
grep -F "$img" SHA256SUMS | sha256sum -c --ignore-missing -
qemu-img resize "$img" 18G
ssh-keygen -q -t ed25519 -N '' -f guest
cat >user-data <<EOF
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
EOF
echo 'instance-id: mediabox-test' > meta-data
cloud-localds seed.img user-data meta-data
accel=(-accel tcg,thread=multi -cpu max)
if [[ -c /dev/kvm ]]; then
    sudo setfacl -m "u:$USER:rw" /dev/kvm
    accel=(-enable-kvm -cpu host)
fi
echo "Virtual machine acceleration: ${accel[*]}"
qemu-system-x86_64 "${accel[@]}" -smp 3 -m 5120 -display none -serial file:boot.log \
    -netdev user,id=nat,hostfwd=tcp:127.0.0.1:2222-:22 -device virtio-net-pci,netdev=nat \
    -drive "file=$img,if=virtio,format=qcow2" -drive file=seed.img,format=raw,if=virtio &
vm=$!
trap 'kill "$vm" 2>/dev/null || true' EXIT
guest() { ssh -p 2222 -i guest -o BatchMode=yes -o StrictHostKeyChecking=accept-new \
    -o UserKnownHostsFile="$PWD/known_hosts" -o ConnectTimeout=5 ubuntu@127.0.0.1 "$@"; }
wait_guest() {
    for i in {1..90}; do
        if guest true 2>/dev/null; then guest cloud-init status --wait; return; fi
        sleep 3
    done
    tail -n 20 boot.log
    exit 1
}
wait_guest
guest 'set -e; cat /etc/os-release; if command -v docker || test -d ~/mediabox-rebuild; then exit 1; fi; echo "Verified clean guest without Docker"'
guest "set -e; curl -fsSL --retry 4 https://raw.githubusercontent.com/jamesvthompson/mediabox2/$GITHUB_SHA/bootstrap.sh -o bootstrap.sh; bash bootstrap.sh --accept-host-setup --revision $GITHUB_SHA -- --preset essential --server jellyfin --yes"
guest "cd mediabox-rebuild && test \"\$(git rev-parse HEAD)\" = $GITHUB_SHA && bash tests/fresh_guest.sh"
guest 'sudo systemctl reboot' || true
sleep 8
wait_guest
guest 'cd mediabox-rebuild && bash tests/fresh_guest.sh reboot'
