#!/usr/bin/env bash
# Local-only candidate rehearsal adapted from Ansible-DEV globals-pilot.sh.
set -euo pipefail
umask 077
[[ $# -le 1 && ${1:-HEAD} != -* ]] || { echo 'Usage: release.sh [commit]' >&2; exit 2; }
cd "$(dirname "$0")"
product=digitalhouses_notify_app
head=$(git rev-parse --verify "${1:-HEAD}^{commit}")
tree=$(git rev-parse "$head:$product")
work=$(mktemp -d "${TMPDIR:-/tmp}/dh-notify-candidate.XXXXXX")
echo "HEAD=$head PRODUCT_TREE=$tree EVIDENCE=$work"
git -C "$(git rev-parse --show-toplevel)" archive --format=tar "$head" "$product" | tar -xf - -C "$work"
candidate="$work/$product"
version=$(awk '$1=="version:"{print $2;exit}' "$candidate/config.yaml")
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
echo "VERSION=$version"

echo 'Phase: exact library source verification'
library_repo=https://github.com/DigitalHouses/dh-app-libraries
# The candidate may have been invoked using an alternate worktree or Git directory.
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE
git init --quiet --bare "$work/libraries"
published=$(gh api --paginate 'repos/DigitalHouses/dh-app-libraries/releases?per_page=100' \
    --jq '.[] | select(.draft == false and .prerelease == false) | .tag_name')
refs=()
for lock in "$candidate"/dh-lib-*.lock.json; do
    [[ $(jq -er .repository "$lock") == "$library_repo" ]]
    tag=$(jq -er .tag "$lock")
    series=${tag%-v*}
    latest=$(awk -v series="$series" '$0 ~ ("^" series "-v[0-9]+\.[0-9]+\.[0-9]+$")' \
        <<<"$published" | sort -V | tail -n 1)
    [[ -n $latest && $tag == "$latest" ]] || {
        echo "BLOCKED: $tag is not the highest published stable tag (found: ${latest:-none})" >&2
        exit 1
    }
    refs+=("refs/tags/$tag:refs/tags/$tag")
done
git -C "$work/libraries" fetch --no-tags --depth=1 "$library_repo" "${refs[@]}"
for lock in "$candidate"/dh-lib-*.lock.json; do
    name=$(basename "$lock" .lock.json | tr '-' '_')
    tag=$(jq -er .tag "$lock")
    commit=$(jq -er .commit "$lock")
    [[ $(git -C "$work/libraries" rev-parse "refs/tags/$tag^{commit}") == "$commit" ]]
    folder=$name
    [[ $name != dh_lib_ui ]] || folder=web
    while IFS=$'\t' read -r file hash; do
        actual=$(git -C "$work/libraries" show "$commit:$name/$folder/$file" | sha256sum)
        [[ ${actual%% *} == "$hash" ]]
    done < <(jq -r '.files|to_entries[]|[.key,.value]|@tsv' "$lock")
done

echo 'Phase: product gate'
bash "$candidate/tests/gate.sh" 2>&1 | tee "$work/tests.log"

echo 'Phase: local architecture builds and smoke'
base=$(awk '$1=="FROM"{print $2;exit}' "$candidate/Dockerfile")
digest=$(skopeo inspect --raw "docker://$base" | sha256sum)
mkdir "$work/recipe"
sed "1s|^FROM $base$|FROM ${base%:*}@sha256:${digest%% *}|" "$candidate/Dockerfile" > "$work/recipe/Dockerfile"
cat >> "$work/recipe/Dockerfile" <<'SMOKE'
RUN --network=none test -x /run.sh && PYTHONPATH=/app python3 -B -c 'import sqlite3, websocket; from service import Service; from notification_core import NotificationQueue; assert sqlite3.sqlite_version and websocket.__version__ == "1.8.0"'
SMOKE
for arch in amd64 arm64; do
    supervisor_arch=$arch
    [[ $arch != arm64 ]] || supervisor_arch=aarch64
    buildctl build --frontend dockerfile.v0 --local "context=$candidate" --local "dockerfile=$work/recipe" \
        --opt "platform=linux/$arch" --opt "build-arg:BUILD_ARCH=$supervisor_arch" \
        --opt "build-arg:BUILD_VERSION=$version" --opt "label:org.opencontainers.image.revision=$head" \
        --progress plain --output "type=oci,dest=$work/$arch.tar" 2>&1 | tee "$work/build-$arch.log"
    skopeo inspect --config "oci-archive:$work/$arch.tar" | jq -e \
        --arg arch "$arch" --arg ha "$supervisor_arch" --arg version "$version" --arg head "$head" \
        '.architecture == $arch and .os == "linux" and .config.Labels["io.hass.arch"] == $ha
         and .config.Labels["io.hass.version"] == $version and .config.Labels["org.opencontainers.image.revision"] == $head'
done
echo "Local candidate checks complete. Independent review and isolated HAOS acceptance remain separate gates."
