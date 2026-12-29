#!/usr/bin/env bash
# Run from a checked-out release or as a standalone download. No Git or host app runtime.
set -Eeuo pipefail
umask 077
die(){ echo "$*" >&2; exit 1; }
usage(){
    echo 'Usage: bash install.sh [--dir PATH] [--ip LAN_IP] [--port 8443] [--storage PATH]...'
    echo '       [--copy-storage SOURCE EMPTY_DESTINATION]'
    echo '       [--remove-storage PATH]... [--prepare-update | --rollback]'
    echo '       [--project COMPOSE_DIR]... [--remove-project COMPOSE_DIR]...'
    echo '       [--legacy OLD_PATH] [--detach-legacy] [--revision SHA] [--accept-host-setup] [--repair-code]'
    echo 'Run as a regular user. Use --storage for each media folder outside the default content directory.'
}
base="$HOME/mediabox-web"
release=1.0.0-beta.1
host= port= legacy= revision= accept=no repair=no detach=no operation=install
remove_storage=()
roots=()
projects=()
remove_projects=()
while (( $# )); do
    case "$1" in
        --dir) base=${2:?missing installation directory}; shift 2 ;;
        --ip) host=${2:?missing IP}; shift 2 ;;
        --port) port=${2:?missing port}; shift 2 ;;
        --legacy) legacy=${2:?missing legacy directory}; shift 2 ;;
        --project) projects+=("${2:?missing Compose directory}"); shift 2 ;;
        --remove-project) remove_projects+=("${2:?missing Compose directory}"); shift 2 ;;
        --storage) roots+=("${2:?missing storage root}"); shift 2 ;;
        --remove-storage) remove_storage+=("${2:?missing storage root}"); shift 2 ;;
        --copy-storage)
            [[ $operation == install ]] || die 'Choose only one manager operation.'
            operation=copy-storage
            copy_paths=("${2:?missing source}" "${3:?missing empty destination}")
            shift 3 ;;
        --prepare-update|--rollback)
            [[ $operation == install ]] || die 'Choose only one manager operation.'
            if [[ $1 == --prepare-update ]]; then operation=prepare; else operation=manager-rollback; fi
            shift ;;
        --revision) revision=${2:?missing revision}; shift 2 ;;
        --accept-host-setup) accept=yes; shift ;;
        --detach-legacy) detach=yes; shift ;;
        --repair-code) repair=yes; shift ;;
        -h|--help) usage; exit 0 ;;
        *) usage; die "Unknown option $1" ;;
    esac
done
(( EUID != 0 )) || die 'Use your regular Ubuntu account. The installer asks for sudo when needed.'
[[ -z ${DOCKER_HOST:-} && -z ${DOCKER_CONTEXT:-} ]] || die 'Unset Docker overrides before setup.'
[[ -z $revision || $revision =~ ^[a-f0-9]{40}$ ]] || die 'Choose a full Git commit ID.'
[[ $base == /* && $base != / && $base != "$HOME" && $(realpath -m "$base") == "$base" && ! -L $base ]] || die 'Use an absolute, dedicated directory without symlinks.'
if [[ -e $base ]]; then
    [[ -d $base && -O $base && -f $base/.manager-install && ! -L $base/.manager-install ]] || die 'This directory already exists. Choose a new --dir. Existing servers use --legacy.'
fi
if [[ $operation != install ]]; then
    [[ -f "$base/compose.yaml" ]] || die 'Install the manager first.'
    [[ -z $legacy$host$port && $repair == no && $detach == no &&
       ${#roots[@]} == 0 && ${#projects[@]} == 0 && ${#remove_projects[@]} == 0 &&
       ${#remove_storage[@]} == 0 ]] || die 'Change manager settings separately.'
    [[ $operation == prepare || -z $revision ]] || die 'This operation uses the installed tools.'
fi
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
    source /etc/os-release
    [[ $ID == ubuntu && $VERSION_ID == 24.04 ]] || die 'Install Docker Engine and the Compose plugin first.'
    if command -v docker >/dev/null; then
        dpkg-query -W -f='${Status}' docker.io 2>/dev/null | grep -q 'install ok installed' || die 'Add the Compose plugin from your Docker provider.'
    fi
    if [[ $accept != yes ]]; then
        [[ -t 0 ]] || die 'Review --accept-host-setup for unattended Docker installation.'
        read -r -p 'Install Ubuntu Docker Engine and Compose, and enable Docker on boot? [y/N] ' answer
        [[ $answer =~ ^[Yy]([Ee][Ss])?$ ]] || die 'No host changes made.'
    fi
    sudo apt-get -o Acquire::Retries=3 update
    sudo env DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=3 --no-remove -y install docker.io docker-compose-v2
    sudo systemctl enable --now docker
fi
[[ $(docker context inspect --format '{{.Endpoints.docker.Host}}') == unix:///var/run/docker.sock && -S /var/run/docker.sock ]] || die 'Select the local Docker Engine.'
d=(docker)
if ! docker info >/dev/null 2>&1; then d=(sudo docker); fi
"${d[@]}" info >/dev/null || die 'Check the local Docker service.'
current=$("${d[@]}" ps -a --filter label=com.docker.compose.project=mediabox-management --format '{{.Label "com.docker.compose.project.working_dir"}}')
while IFS= read -r location; do
    [[ -z $location || $location == "$base" ]] || die "A manager already exists at $location. Use the same --dir."
done <<< "$current"
manager_change() {
    local image=$1
    shift
    "${d[@]}" run --rm --pull=never --name mediabox-management-updater --network none \
        --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
        --read-only --tmpfs /tmp --group-add "$(stat -c %g /var/run/docker.sock)" \
        --mount "type=bind,source=$base,target=$base" \
        --mount type=bind,source=/var/run/docker.sock,target=/var/run/docker.sock \
        "$image" /opt/mediabox/lib/manager_upgrade.py "$base" "$operation" "$@"
}
if [[ $operation == manager-rollback || $operation == copy-storage ||
        ( $operation == install && -f "$base/.manager-recovery.json" && -f "$base/.manager-tool" ) ]]; then
    [[ -f "$base/.manager-tool" && ! -L "$base/.manager-tool" ]] || die 'No verified local manager tool.'
    tool=$(<"$base/.manager-tool")
    [[ $tool =~ ^sha256:[a-f0-9]{64}$ ]] || die 'Check the local manager tool.'
    if [[ $operation == copy-storage ]]; then
        for dir in "${copy_paths[@]}"; do
            [[ -d $dir && $dir == /* && $dir != / && $(realpath -- "$dir") == "$dir" ]] || die 'Choose existing absolute folders without links.'
        done
        manager_change "$tool" "${copy_paths[@]}"
        exit 0
    fi
    if [[ $operation == install ]]; then
        # Recovery must run before validating paths from an interrupted new configuration.
        operation=recover
        manager_change "$tool"
        echo 'Previous manager recovered. Check the result before retrying your changes.'
        exit 0
    fi
    manager_change "$tool"
    echo 'Previous manager build restored and healthy.'
    exit 0
fi
# Retain a custom LAN address and port on a reinstall or storage change.
if [[ -n $current && ( -z $host || -z $port ) ]]; then
    saved=$("${d[@]}" inspect --format '{{range .Config.Env}}{{println .}}{{end}}' mediabox-management-worker-1 2>/dev/null || true)
    host=${host:-$(sed -n 's/^MB_HOST=//p' <<< "$saved")}
    port=${port:-$(sed -n 's/^MB_PORT=//p' <<< "$saved")}
fi
port=${port:-8443}
if [[ -z $host ]]; then
    host=$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<NF;i++) if($i=="src"){print $(i+1); exit}}')
fi
ip -o -4 addr show up | awk '{print $4}' | cut -d/ -f1 | grep -Fxq "$host" || die 'Select a LAN IPv4 address with --ip.'
for dir in "$legacy" "${roots[@]}" "${projects[@]}"; do
    [[ -z $dir ]] && continue
    [[ -d $dir && "$dir" = /* && "$dir" != / && $(realpath "$dir") == "$dir" && "$dir" != "$HOME" ]] || die "Expected existing absolute unlinked directory: $dir"
done
source_dir=$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")
if [[ -n $revision || ! -f "$source_dir/manager/Dockerfile" || ${BASH_SOURCE[0]##*/} != install.sh ]]; then
    repository=${MB_REPOSITORY:-mediaboxstack/Mediabox}
    ref="refs/tags/v$release"
    if [[ $repository == jamesvthompson/mediabox2 ]]; then ref=refs/heads/web-manager; fi
    [[ $repository =~ ^[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+$ ]] || die 'Expected an owner/repository.'
    work=$(mktemp -d)
    trap 'rm -rf -- "$work"' EXIT
    curl -fsSL --retry 4 "https://codeload.github.com/$repository/tar.gz/${revision:-$ref}" -o "$work/src.tgz"
    # Keep the download private but retain normal read access inside the images.
    (umask 022; tar -xzf "$work/src.tgz" --strip-components=1 -C "$work")
    source_dir=$work
fi
version=$revision
if [[ -z $version ]]; then
  version=$(
    cd "$source_dir"
    sha256sum install.sh lib/*.py web/* webserver/*.py manager/{init.py,Dockerfile} modules/*.yml \
        ovpn/check.py compose.base.yml icons/*.png .dockerignore |
        sha256sum | cut -c1-16
  )
fi
tag=${version:0:16}
for component in worker web; do
    # Never retag the images needed to recover a running manager.
    if found=$("${d[@]}" image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' \
                   "mediabox-$component:$tag" 2>/dev/null); then
        [[ $found == "$version" ]] || die "Conflicting local manager tag $tag."
        continue
    fi
    "${d[@]}" build --label "org.opencontainers.image.version=$release" --target "$component" -f "$source_dir/manager/Dockerfile" \
        --label "org.opencontainers.image.revision=$version" -t "mediabox-$component:$tag" "$source_dir"
done
if [[ $operation == prepare ]]; then
    manager_change "mediabox-worker:$tag" "$version" "$release"
    echo "Staged $version. Apply the reviewed build under manager settings."
    exit 0
fi
mkdir -p "$base"
touch "$base/.manager-install"
chmod 700 "$base"
# Creation of TLS credentials and configuration runs inside the worker image.
opts=(--base "$base" --release "$release" --host "$host" --port "$port" --version "$version" --gid "$(stat -c %g /var/run/docker.sock)" --machine "$(hostname)")
[[ -z $legacy || $detach == no ]] || die 'Choose either --legacy or --detach-legacy.'
[[ -n $legacy ]] && opts+=(--legacy "$legacy")
[[ $detach == yes ]] && opts+=(--detach-legacy)
[[ $repair == yes ]] && opts+=(--repair-code)
for dir in "${roots[@]}"; do opts+=(--storage "$dir"); done
for dir in "${remove_storage[@]}"; do opts+=(--remove-storage "$dir"); done
for dir in "${projects[@]}"; do opts+=(--project "$dir"); done
for dir in "${remove_projects[@]}"; do opts+=(--remove-project "$dir"); done
for dir in /dev/disk/by-uuid /dev/dri /dev/net/tun /dev/nvidiactl /dev/nvidia[0-9]*; do
    [[ -e $dir ]] && opts+=(--device "$dir")
done
initialize_manager() {
    "${d[@]}" run --rm --network none --user "$(id -u):$(id -g)" --cap-drop ALL \
        --mount "type=bind,source=$base,target=/install" "mediabox-worker:$tag" \
        /opt/mediabox/manager/init.py "${opts[@]}" "$@"
}
# Validate the complete set including approvals retained across upgrades.
locations=$(initialize_manager --check-paths)
while IFS= read -r dir; do
    [[ -z $dir ]] && continue
    [[ -d $dir && $dir != "$HOME" && $(realpath -- "$dir") == "$dir" ]] || die "Approved directory missing or linked: $dir"
done <<< "$locations"
manager_change "mediabox-worker:$tag" "${opts[@]}"
echo "Open https://$host:$port on your trusted network."
echo "Check the certificate fingerprint in $base/fingerprint.txt against your browser."
cat "$base/fingerprint.txt"
if [[ -s "$base/web/pairing" ]]; then
    printf 'One-use pairing code (keep private)  '
    cat "$base/web/pairing"
fi
echo "Management files: $base"
