#!/usr/bin/env bash
set -euo pipefail

version=0.77.0
case "$(uname -m)" in
  x86_64)
    archive_arch=64bit
    digest=c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6
    ;;
  aarch64|arm64)
    archive_arch=ARM64
    digest=fd74c0251b136a68532f1cdbe38c3a52c2da1b4f11b0b81f643babfbc36ca595
    ;;
  *)
    echo 'Unsupported architecture for the pinned Trivy release.' >&2
    exit 2
    ;;
esac
scratch="$(mktemp -d)"
out=deploy/image-scan
mkdir -p "$out"
trap 'rm -rf -- "$scratch"' EXIT
curl --fail --silent --show-error --location --max-time 120 \
  "https://github.com/aquasecurity/trivy/releases/download/v${version}/trivy_${version}_Linux-${archive_arch}.tar.gz" \
  --output "$scratch/trivy.tar.gz"
printf '%s  %s\n' "$digest" "$scratch/trivy.tar.gz" | sha256sum --check --
tar -xzf "$scratch/trivy.tar.gz" -C "$scratch" trivy
trivy=("$scratch/trivy" --cache-dir "$scratch/cache")
"${trivy[@]}" --version > "$out/scanner.txt"
if ! "${trivy[@]}" image --download-db-only; then
  echo 'BLOCKED: vulnerability database download failed.' | tee "$out/status.txt"
  exit 2
fi
cp "$scratch/cache/db/metadata.json" "$out/database.json"
for service in backend frontend demo; do
  image="performance-evaluator-${service}:local"
  "${trivy[@]}" image --image-src docker --scanners vuln --offline-scan \
    --skip-db-update --skip-java-db-update --format json --output "$out/$service.json" "$image"
done
