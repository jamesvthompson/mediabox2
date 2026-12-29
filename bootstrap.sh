#!/usr/bin/env bash
# Fresh Ubuntu Server bootstrap. Keep the launcher and app data owned by the user.
set -Eeuo pipefail
die() { printf '%s\n' "$*" >&2; exit 1; }
repo=https://github.com/jamesvthompson/mediabox2.git
dest="$HOME/mediabox-rebuild"
revision=
accept=no
here=$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")
if [[ -f "$here/mediabox.sh" && -f "$here/lib/mediabox.py" && -d "$here/.git" ]]; then
    dest=$here
fi
while (( $# )); do
    case "$1" in
        --help|-h) echo 'Usage: bash bootstrap.sh [--dir PATH] [--accept-host-setup] [--revision COMMIT] [-- install-options]'
                   echo 'Host setup permits installing missing Ubuntu packages and granting this account Docker access.'
                   echo 'Run from a normal account. With no install options, follow the prompts.'
                   exit 0 ;;
        --accept-host-setup) accept=yes; shift ;;
        --dir) dest=${2:?Missing installation directory}; shift 2 ;;
        --revision) revision=${2:?Missing revision}; shift 2 ;;
        --) shift; break ;;
        *) break ;;
    esac
done
(( EUID != 0 )) || die 'Use your regular Ubuntu account. The installer asks for sudo only for host setup.'
# shellcheck source=/dev/null
source /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 ]] || die 'Automatic host setup supports Ubuntu 24.04. For other hosts follow the manual install guide.'
[[ -z $revision || $revision =~ ^[a-f0-9]{40}$ ]] || die 'Use a full Git commit ID.'
[[ -z ${DOCKER_HOST:-} && -z ${DOCKER_CONTEXT:-} ]] || die 'Unset Docker overrides before local host setup.'
[[ ! -L $dest && $dest == /* && $dest != / ]] || die 'Choose an absolute, unlinked installation directory.'
if [[ -e $dest ]]; then
    [[ -d $dest/.git && -f $dest/mediabox.sh && -O $dest ]] || die "Destination already exists. Choose another --dir instead of $dest."
    [[ $(git -C "$dest" remote get-url origin) == "$repo" && $(git -C "$dest" branch --show-current) == rebuild ]] || die 'Use a clean Mediabox rebuild checkout or a new --dir.'
    [[ -z $revision || $(git -C "$dest" rev-parse HEAD) == "$revision" ]] || die 'Existing checkout differs from the requested revision.'
fi
user=$(id -un)
missing=()
installed() { [[ $(dpkg-query -W -f='${Status}' "$1" 2>/dev/null || :) == 'install ok installed' ]]; }
for pkg in ca-certificates curl git python3 iproute2 util-linux openssl whiptail; do
    installed "$pkg" || missing+=("$pkg")
done
start=no
if ! command -v docker >/dev/null; then
    for pkg in docker-ce docker-ce-cli containerd.io podman-docker; do
        if installed "$pkg"; then die "Found an existing $pkg installation. Repair Docker and Compose first."; fi
    done
    missing+=(docker.io docker-compose-v2)
    start=yes
else
    [[ $(docker context inspect --format '{{.Endpoints.docker.Host}}') == unix://* ]] || die 'Select a local Docker context.'
    if ! docker compose version >/dev/null 2>&1; then
        installed docker.io || die 'Install the Compose plugin from the same provider as your Docker Engine.'
        missing+=(docker-compose-v2)
    fi
fi
grant=no
if [[ $start == yes ]] || ! docker info >/dev/null 2>&1; then
    if [[ $start != yes ]]; then
        [[ $(docker context inspect --format '{{.Endpoints.docker.Host}}') == unix:///var/run/docker.sock ]] || die 'Check access to your local Docker context.'
        systemctl is-active --quiet docker || die 'Existing Docker service is not running. Check systemctl status docker.'
    fi
    grant=yes
fi
if (( ${#missing[@]} )) || [[ $grant == yes ]]; then
    command -v sudo >/dev/null || die 'Host setup requires sudo.'
    if (( ${#missing[@]} )); then printf 'Install missing Ubuntu packages: %s\n' "${missing[*]}"; fi
    if [[ $grant == yes ]]; then
        echo "Allow $user to control local Docker. This gives administrator-level control over this host."
    fi
    if [[ $accept != yes ]]; then
        [[ -t 0 ]] || die 'Run interactively to approve host setup or review --accept-host-setup.'
        read -r -p 'Continue with these host changes? [y/N] ' answer
        [[ $answer =~ ^[Yy]([Ee][Ss])?$ ]] || die 'Cancelled before host setup.'
    fi
    if ! sudo -n true 2>/dev/null; then sudo -v; fi
    if (( ${#missing[@]} )); then
        sudo apt-get -o Acquire::Retries=3 update
        sudo env DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=3 --no-remove -y install "${missing[@]}"
    fi
    if [[ $start == yes ]]; then sudo systemctl enable --now docker; fi
fi
as_user=()
if [[ $grant == yes ]] && ! docker info >/dev/null 2>&1; then
    getent group docker >/dev/null || die 'Missing Docker group. Check the Docker installation.'
    sudo docker info >/dev/null || die 'Local Docker engine is unavailable.'
    if ! id -nG "$user" | tr ' ' '\n' | grep -qx docker; then sudo usermod -aG docker "$user"; fi
    as_user=(sudo -H -u "$user" --)
    echo 'This installer can use Docker now. Sign in again before using Docker from your original shell.'
fi
if [[ ! -d $dest/.git ]]; then
    umask 077
    git clone --branch rebuild --single-branch --depth 1 "$repo" "$dest"
    if [[ -n $revision && $(git -C "$dest" rev-parse HEAD) != "$revision" ]]; then
        git -C "$dest" fetch --depth 1 origin "$revision"
        git -C "$dest" switch -C rebuild "$revision"
    fi
fi
cd "$dest"
printf 'Using %s at %s\n' "$dest" "$(git rev-parse --short HEAD)"
"${as_user[@]}" ./mediabox.sh doctor
if [[ -e .env ]]; then
    echo 'Already configured. Your existing installation has been kept.'
    exec "${as_user[@]}" ./mediabox.sh status
fi
if [[ ! -e $HOME/.local/bin/mediabox && ! -L $HOME/.local/bin/mediabox ]]; then
    ./mediabox.sh link
fi
exec "${as_user[@]}" ./mediabox.sh install "$@"
