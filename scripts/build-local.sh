
#!/usr/bin/env bash
set -Eeuo pipefail

# ---------------------------------------
# Configuration
# ---------------------------------------

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE_PREFIX="${IMAGE_PREFIX:-devops-play}"
TAG="${TAG:-1.0}"

ALL_SERVICES=(auth products orders gateway)

# ---------------------------------------
# Logging
# ---------------------------------------

log() {
    echo "[$(date '+%H:%M:%S')] $*"
}

error() {
    echo "[ERROR] $*" >&2
    exit 1
}

# ---------------------------------------
# Dependencies
# ---------------------------------------

for cmd in docker sudo grep; do
    command -v "$cmd" >/dev/null 2>&1 ||
        error "$cmd is not installed."
done

docker info >/dev/null 2>&1 ||
    error "Docker daemon is not running or accessible."

sudo -v || error "Cannot obtain sudo privileges."

# ---------------------------------------
# Select services
# ---------------------------------------

if [[ $# -eq 0 ]]; then
    SERVICES=("${ALL_SERVICES[@]}")
else
    SERVICES=("$@")
fi

for svc in "${SERVICES[@]}"; do
    [[ " ${ALL_SERVICES[*]} " == *" $svc "* ]] ||
        error "Unknown service: $svc"

    [[ -d "$PROJECT_ROOT/services/$svc" ]] ||
        error "Missing directory: services/$svc"
done

cd "$PROJECT_ROOT"

# ---------------------------------------
# Build images
# ---------------------------------------

log "Starting image builds..."

for svc in "${SERVICES[@]}"; do
    image="$IMAGE_PREFIX/$svc:$TAG"

    log "Building $image"

    docker build \
        --tag "$image" \
        "services/$svc"
done

# ---------------------------------------
# Import images into k3s
# ---------------------------------------

log "Importing images into k3s containerd..."

for svc in "${SERVICES[@]}"; do
    image="$IMAGE_PREFIX/$svc:$TAG"

    log "Importing $image"

    docker save "$image" |
        sudo k3s ctr -n k8s.io images import -
done

# ---------------------------------------
# Verify images
# ---------------------------------------

log "Verifying imported images..."

IMPORTED_IMAGES="$(sudo k3s ctr -n k8s.io images ls)"

for svc in "${SERVICES[@]}"; do
    image="$IMAGE_PREFIX/$svc:$TAG"

    if ! grep -Fq "$image" <<< "$IMPORTED_IMAGES"; then
        error "Image not found in k3s: $image"
    fi

    log "Verified: $image"
done

log "All requested images built and imported successfully."
