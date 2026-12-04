#!/usr/bin/env bash
# DH Notify local release. Default is rehearsal; --release explicitly publishes and merges a ready PR.
set -Eeuo pipefail
umask 077
mode=pilot
workers=${DH_TEST_WORKERS:-2}
[[ "$workers" =~ ^([1-9]|1[0-6])$ ]] || { echo "DH_TEST_WORKERS must be 1..16" >&2; exit 2; }
if [[ "${1:-}" = --release ]]; then mode=release; shift; fi
pr=${1:-}
[[ $# = 1 && "$pr" =~ ^[1-9][0-9]*$ ]] || { echo "Usage: release.sh [--release] PR_NUMBER" >&2; exit 2; }
repo=DigitalHouses/home-assistant-apps
app=digitalhouses_notify_app
registry=ghcr.io/digitalhouses/dh-registry-test
if [[ "$mode" = release ]]; then registry=ghcr.io/digitalhouses/$app; fi
lock_owned=0
merge_lock_owned=0
gate_pending=0
merge_lock_ref="heads/dh-release-lock/monorepo-merge"
lock_ref="heads/dh-release-lock/$app"
cleanup() {
  local code=$?
  if (( gate_pending && code != 0 )); then
    gh api -X POST "repos/$repo/statuses/$head" -f state=failure -f context='DH LOCAL CI' -f description='Local release interrupted; inspect evidence' >/dev/null || true
  fi
  if (( merge_lock_owned )); then
    gh api -X DELETE "repos/$repo/git/refs/$merge_lock_ref" >/dev/null || echo "MERGE LOCK CLEANUP FAILED: $merge_lock_ref" >&2
  fi
  if (( lock_owned )); then
    if ! gh api -X DELETE "repos/$repo/git/refs/$lock_ref" >/dev/null; then
      echo "LOCK CLEANUP FAILED: $lock_ref" >&2
    fi
  fi
  exit "$code"
}
trap cleanup EXIT
auth=/root/.docker/config.json
work=$(mktemp -d "${TMPDIR:-/tmp}/dh-notify-local.XXXXXX")
start=$(date +%s)
trap 'echo "FAILED at line $LINENO; evidence: $work" >&2' ERR
phase() { echo "PHASE $1 $(date -u +%FT%TZ)"; }
phase checkout
git init -q "$work/source"
cd "$work/source"
git remote add origin "https://github.com/$repo.git"
meta=$(gh pr view "$pr" -R "$repo" --json headRefOid,baseRefName,isCrossRepository,state,author,isDraft)
jq -e '.baseRefName=="main" and .isCrossRepository==false and .state=="OPEN" and .author.login=="DigitalHouses"' <<<"$meta" >/dev/null
head=$(jq -r .headRefOid <<<"$meta")
if [[ "$mode" = release ]]; then
  jq -e '.isDraft==false' <<<"$meta" >/dev/null || { echo 'BLOCKED: product PR must be ready, not Draft' >&2; exit 1; }
  gh api "repos/$repo/rules/branches/main" | jq -e '[.[]|select(.type=="required_status_checks")|.parameters.required_status_checks[].context]|index("DH LOCAL CI")!=null' >/dev/null
  for workflow in auto-merge.yml validate.yml; do
    test "$(gh api "repos/$repo/actions/workflows/$workflow" --jq .state)" = disabled_manually
  done
fi
# GitHub may briefly serve a stale synthetic merge ref after a branch update.
# Fetch both refs in one request and require both exact parents before testing.
candidate_ready=0
for attempt in 1 2 3 4 5; do
  git fetch --no-tags --depth 2 origin \
    "+refs/heads/main:refs/remotes/origin/main" \
    "+refs/pull/$pr/merge:refs/remotes/origin/candidate"
  base=$(git rev-parse refs/remotes/origin/main)
  merge=$(git rev-parse refs/remotes/origin/candidate)
  if [[ "$(git rev-parse "$merge^1")" = "$base" && "$(git rev-parse "$merge^2")" = "$head" ]]; then
    candidate_ready=1
    break
  fi
  test "$(gh pr view "$pr" -R "$repo" --json headRefOid --jq .headRefOid)" = "$head"
  echo "Waiting for fresh GitHub merge ref (attempt $attempt)" >&2
  sleep 2
done
test "$candidate_ready" = 1 || { echo 'BLOCKED: no current merge candidate' >&2; exit 1; }
tree=$(git rev-parse "$merge^{tree}")
base_product=""
if git cat-file -e "$base:$app" 2>/dev/null; then base_product=$(git rev-parse "$base:$app"); fi
test -z "$base_product" || { echo "This initial-release path is only for a new product" >&2; exit 1; }
tested_product=$(git rev-parse "$merge:$app")
# A product-only candidate can be revalidated against a newer unrelated main.
# Never accept an outdated GitHub merge ref or a changed tested product tree.
revalidate_candidate() {
  local current candidate parent attempt paths
  test "$(gh pr view "$pr" -R "$repo" --json headRefOid --jq .headRefOid)" = "$head"
  for attempt in 1 2 3; do
    git fetch --no-tags --depth 2 origin       "+refs/heads/main:refs/remotes/origin/main"       "+refs/pull/$pr/merge:refs/remotes/origin/candidate"
    current=$(git rev-parse refs/remotes/origin/main)
    candidate=$(git rev-parse refs/remotes/origin/candidate)
    parent=$(git rev-parse "$candidate^1")
    if [[ "$parent" = "$current" ]]; then
      test "$(git rev-parse "$candidate^2")" = "$head"
      test "$current" = "$base" # initial product and shared registry changes: strict base
      git diff --quiet "$base" "$current" -- AGENTS.md docs/standards/ .github/ scripts/ digitalhouses-stats/digitalhouses_stats/product_registry.json
      test "$(git rev-parse "$candidate:$app")" = "$tested_product"
      paths=$(git diff --name-only "$current" "$candidate")
      test -z "$(printf '%s\n' "$paths" | grep -Ev "^($app/|README\.md$|digitalhouses-stats/digitalhouses_stats/product_registry\.json$|scripts/(ci_scope|dev_check|validate_repository)\.py$|scripts/validators/products/notify_app\.py$)" || true)"
      revalidated_base=$current
      revalidated_merge=$candidate
      echo "REVALIDATED base=$current candidate=$candidate product=$tested_product"
      return 0
    fi
    sleep 1
  done
  echo 'BLOCKED: stale merge ref; retry with current candidate' >&2
  return 1
}
# Short shared lock for cooperating monorepo release entrypoints only.
acquire_merge_lock() {
  local attempt
  for attempt in 1 2 3 4 5; do
    if gh api -X POST "repos/$repo/git/refs" -f ref="refs/$merge_lock_ref" -f sha="$head" > "$work/merge-lock.json" 2>"$work/merge-lock.err"; then
      merge_lock_owned=1
      return 0
    fi
    if ! gh api "repos/$repo/git/refs/$merge_lock_ref" >/dev/null 2>&1; then
      cat "$work/merge-lock.err" >&2
      return 1
    fi
    sleep 2
  done
  echo 'BLOCKED: repository merge lock occupied' >&2
  return 1
}
# Rehearsal accepts only a product-local change.
paths=$(git diff --name-only "$base" "$merge")
test -n "$paths"
test -z "$(printf '%s\n' "$paths" | grep -Ev "^($app/|README\.md$|digitalhouses-stats/digitalhouses_stats/product_registry\.json$|scripts/(ci_scope|dev_check|validate_repository)\.py$|scripts/validators/products/notify_app\.py$)" || true)"
git archive "$merge" "$app" | tar -x -C "$work"
d="$work/$app"
version=$(awk '$1=="version:"{print $2;exit}' "$d/config.yaml")
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
tag="pilot-notify-${head:0:8}-$(date -u +%Y%m%d-%H%M%S)-${work##*.}"
if [[ "$mode" = release ]]; then
  test "$version" = 0.1.0
  test "$(awk '$1=="image:"{print $2;exit}' "$d/config.yaml")" = "$registry"
  grep -Fxq "## $version" "$d/CHANGELOG.md"
  grep -Fq "ARG BUILD_VERSION=\"$version\"" "$d/Dockerfile"
  tag=$version
  release_tag="$app-v$version"
  # Atomically reserve this product across both DEV workspaces.
  gh api -X POST "repos/$repo/git/refs" -f ref="refs/$lock_ref" -f sha="$head" >/dev/null
  lock_owned=1
  gh api -X POST "repos/$repo/statuses/$head" -f state=pending -f context='DH LOCAL CI' -f description='Local release gate running' >/dev/null
  gate_pending=1
  if gh release view "$release_tag" -R "$repo" >/dev/null 2>&1; then echo 'Refusing existing release' >&2; exit 1; fi
  git ls-remote --exit-code origin "refs/tags/$release_tag" > "$work/tag-check" && { echo 'Refusing existing Git tag' >&2; exit 1; } || test "$?" = 2
fi
echo "HEAD=$head BASE=$base TREE=$tree VERSION=$version TAG=$tag EVIDENCE=$work"
phase libraries
published=$(gh api --paginate 'repos/DigitalHouses/dh-app-libraries/releases?per_page=100' --jq '.[] | select(.draft == false and .prerelease == false) | .tag_name')
# Check only actual pinned dependencies; no global repository/product suites.
# Native Git object cache; validate every requested tag against its exact lock.
# Cache writes are serialized only during the one batch fetch; no lock for reads.
cache_root="${XDG_CACHE_HOME:-$HOME/.cache}/digitalhouses"
mkdir -p "$cache_root"
libs="$cache_root/dh-app-libraries.git"
tagrefs=()
for lock in "$d"/dh-lib-*.lock.json; do
  t=$(jq -er '.tag' "$lock")
  series=${t%-v*}
  latest=$(awk -v series="$series" '$0 ~ ("^" series "-v[0-9]+\.[0-9]+\.[0-9]+$")' <<<"$published" | sort -V | tail -n 1)
  test "$t" = "$latest"
  git check-ref-format "refs/tags/$t"
  tagrefs+=("+refs/tags/$t:refs/tags/$t")
done
(
  flock -x 9
  if [[ ! -d "$libs" ]]; then
    git init -q --bare "$libs"
    git -C "$libs" remote add origin https://github.com/DigitalHouses/dh-app-libraries.git
  fi
  test "$(git -C "$libs" remote get-url origin)" = https://github.com/DigitalHouses/dh-app-libraries.git
  git -C "$libs" fetch --no-tags --depth 1 origin "${tagrefs[@]}"
  # Validate tag identities while the cache ref updates are locked.
  for lock in "$d"/dh-lib-*.lock.json; do
    t=$(jq -er '.tag' "$lock"); commit=$(jq -er '.commit' "$lock")
    test "$(git -C "$libs" rev-parse "refs/tags/$t^{commit}")" = "$commit"
  done
) 9>"$cache_root/dh-app-libraries.lock"
for lock in "$d"/dh-lib-*.lock.json; do
  name=$(basename "$lock" .lock.json | tr '-' '_')
  t=$(jq -r .tag "$lock")
  commit=$(jq -r .commit "$lock")
  test "$(jq -r .repository "$lock")" = https://github.com/DigitalHouses/dh-app-libraries
  while IFS=$'\t' read -r file hash; do
    if [[ "$name" = dh_lib_ui ]]; then path="$name/web/$file"; else path="$name/$name/$file"; fi
    actual=$(git -C "$libs" show "$commit:$path" | sha256sum | cut -d' ' -f1)
    test "$actual" = "$hash"
    test "$(sha256sum "$d/rootfs/app/$name/$file" | cut -d' ' -f1)" = "$hash"
  done < <(jq -r '.files|to_entries[]|[.key,.value]|@tsv' "$lock")
  echo "LOCK_PASS $name $t"
done
phase tests
# Owner-approved R01 exception: Browser UI acceptance deferred to manual HAOS install; no HAOS touched here.
# Validate the full exact merge candidate metadata before building the product.
git checkout --detach -q "$merge"
python3 scripts/validate_repository.py
python3 scripts/release_candidates.py --base "$base" --head "$merge" --validate
mkdir "$work/build" "$work/gate" "$work/arm-smoke"
# Freeze shared base for both test and image outputs, without changing source.
base_image=$(awk '$1=="FROM"{print $2;exit}' "$d/Dockerfile")
test "$base_image" = ghcr.io/home-assistant/base:latest
base_digest=$(skopeo inspect --raw --authfile "$auth" "docker://$base_image" | sha256sum | cut -d' ' -f1)
sed "s|^FROM $base_image$|FROM ghcr.io/home-assistant/base@sha256:$base_digest|" "$d/Dockerfile" > "$work/build/Dockerfile"
cp "$work/build/Dockerfile" "$work/gate/Dockerfile"
cp "$work/build/Dockerfile" "$work/arm-smoke/Dockerfile"
cat > "$work/smoke" <<'EOF'
RUN --network=none test -x /run.sh && PYTHONPATH=/app python3 -B -c 'import sqlite3, websocket; from service import Service; from notification_core import NotificationQueue; assert sqlite3.sqlite_version and websocket.__version__ == "1.8.0"'
EOF
cat "$work/smoke" >> "$work/gate/Dockerfile"
cat "$work/smoke" >> "$work/arm-smoke/Dockerfile"
cat >> "$work/gate/Dockerfile" <<'EOF'
RUN apk add --no-cache py3-yaml py3-websockets py3-pytest py3-pytest-xdist
COPY . /tmp/dh-test
WORKDIR /tmp/dh-test
ARG DH_TEST_RUN
ARG DH_TEST_WORKERS
RUN --network=none bash -n rootfs/run.sh && export PYTHONPATH=/app:/tmp/dh-test/tests && python3 -c "import websockets.sync.server" && python3 -m pytest -q -p no:cacheprovider -n "$DH_TEST_WORKERS" --durations=5 tests
EOF
build() {
  local arch=$1 ha=$2 recipe=$3; shift 3
  buildctl build --frontend dockerfile.v0 --local context="$d" --local dockerfile="$recipe" --opt "platform=linux/$arch" --opt "build-arg:BUILD_ARCH=$ha" --opt "build-arg:BUILD_VERSION=$version" --progress plain "$@"
}
time build amd64 amd64 "$work/gate" --opt "build-arg:DH_TEST_RUN=$tag-$(date +%s%N)" --opt "build-arg:DH_TEST_WORKERS=$workers" > "$work/tests.log" 2>&1 &
test_pid=$!
time build arm64 aarch64 "$work/arm-smoke" > "$work/arm-smoke.log" 2>&1 &
arm_pid=$!
failed=0
wait "$test_pid" || failed=1
wait "$arm_pid" || failed=1
test "$failed" = 0
grep -E '[0-9]+ passed.* in [0-9.]+s' "$work/tests.log"
if grep -Eq '[0-9]+ (skipped|xfailed|xpassed)' "$work/tests.log"; then exit 1; fi
phase build
for a in amd64 arm64; do
  ha=$a; [[ "$a" != arm64 ]] || ha=aarch64
  time build "$a" "$ha" "$work/build" --opt "label:org.opencontainers.image.revision=$head" --output "type=oci,tar=false,dest=$work/$a" > "$work/build-$a.log" 2>&1
  jq -e '.manifests|length==1' "$work/$a/index.json" >/dev/null
done
mkdir -p "$work/oci/blobs/sha256"
cp "$work/amd64/oci-layout" "$work/oci/oci-layout"
cp -n "$work/amd64/blobs/sha256/"* "$work/oci/blobs/sha256/"
cp -n "$work/arm64/blobs/sha256/"* "$work/oci/blobs/sha256/"
jq -n --slurpfile x "$work/amd64/index.json" --slurpfile y "$work/arm64/index.json" '{schemaVersion:2,mediaType:"application/vnd.oci.image.index.v1+json",manifests:[$x[0].manifests[0],$y[0].manifests[0]]}' > "$work/index-manifest.json"
digest=$(sha256sum "$work/index-manifest.json" | cut -d' ' -f1)
cp "$work/index-manifest.json" "$work/oci/blobs/sha256/$digest"
jq -n --arg d "sha256:$digest" --argjson size "$(stat -c %s "$work/index-manifest.json")" --arg tag "$tag" '{schemaVersion:2,manifests:[{mediaType:"application/vnd.oci.image.index.v1+json",digest:$d,size:$size,annotations:{"org.opencontainers.image.ref.name":$tag}}]}' > "$work/oci/index.json"
phase publish
# Recheck the stable library set immediately before publication.
test "$published" = "$(gh api --paginate 'repos/DigitalHouses/dh-app-libraries/releases?per_page=100' --jq '.[] | select(.draft == false and .prerelease == false) | .tag_name')"
revalidate_candidate
target="docker://$registry:$tag"
if skopeo inspect --raw --authfile "$auth" "$target" > "$work/existing.json" 2>"$work/existing.err"; then echo 'Refusing existing tag' >&2; exit 1; fi
grep -qi 'manifest unknown' "$work/existing.err"
time skopeo copy --all --format oci --dest-authfile "$auth" "oci:$work/oci:$tag" "$target"
phase verify
skopeo inspect --raw --authfile "$auth" "$target" > "$work/remote.json"
jq -e '[.manifests[].platform.architecture]|sort==["amd64","arm64"]' "$work/remote.json" >/dev/null
verify_platform() {
  local a=$1 ha ld rd
  ha=$a; [[ "$a" != arm64 ]] || ha=aarch64
  ld=$(jq -r '.manifests[0].digest' "$work/$a/index.json")
  rd=$(jq -r --arg a "$a" '.manifests[]|select(.platform.architecture==$a)|.digest' "$work/remote.json")
  test "$ld" = "$rd"
  skopeo inspect --config --authfile "$auth" "docker://$registry@$rd" | jq -e --arg a "$a" --arg ha "$ha" --arg v "$version" --arg head "$head" '.architecture==$a and .os=="linux" and .config.Labels["io.hass.arch"]==$ha and .config.Labels["io.hass.version"]==$v and .config.Labels["org.opencontainers.image.revision"]==$head' >/dev/null
}
verify_platform amd64 &
verify_amd_pid=$!
verify_platform arm64 &
verify_arm_pid=$!
failed=0
wait "$verify_amd_pid" || failed=1
wait "$verify_arm_pid" || failed=1
test "$failed" = 0
# New public product: anonymous pull must work before catalog exposure.
if [[ "$mode" = release ]]; then
  printf '{"auths":{}}' > "$work/anonymous.json"
  skopeo inspect --raw --authfile "$work/anonymous.json" "$target" > "$work/public.json"
  cmp "$work/public.json" "$work/remote.json"
fi
remote_digest=sha256:$(sha256sum "$work/remote.json" | cut -d' ' -f1)
if [[ "$mode" = release ]]; then
  phase merge
  test "$(gh pr view "$pr" -R "$repo" --json headRefOid --jq .headRefOid)" = "$head"
  test "$(gh pr view "$pr" -R "$repo" --json isDraft --jq .isDraft)" = false
  acquire_merge_lock
  revalidate_candidate
  gh pr comment "$pr" -R "$repo" --body "Local release PASS: head \`$head\`, base \`$base\`, tested tree \`$tree\`, revalidated base \`$revalidated_base\`, revalidated candidate \`$revalidated_merge\`. Image \`$registry:$version@$remote_digest\`. All product Python tests passed without skips; pinned dependencies and amd64/arm64 manifest/config verified. Owner-approved R01 exception: browser test and HAOS field acceptance deferred to manual install; not claimed PASS."
  gh api -X POST "repos/$repo/statuses/$head" -f state=success -f context='DH LOCAL CI' -f description='Python tests and images verified; UI exception documented' >/dev/null
  gh pr merge "$pr" -R "$repo" --merge --match-head-commit "$head"
  gate_pending=0
  merged=$(gh pr view "$pr" -R "$repo" --json mergeCommit --jq .mergeCommit.oid)
  git fetch --no-tags --depth 2 origin "$merged"
  test "$(git rev-parse "$merged:$app")" = "$tested_product"
  gh api -X DELETE "repos/$repo/git/refs/$merge_lock_ref" >/dev/null
  merge_lock_owned=0
  phase release
  notes="$work/release-notes.md"
  awk -v v="$version" '$0=="## "v{p=1;next} p&&/^## /{exit} p{print}' "$d/CHANGELOG.md" > "$notes"
  printf '\nSource PR head: %s\nMerged commit: %s\nTested tree: %s\nRevalidated base: %s\nRevalidated candidate: %s\nImage: %s:%s@%s\n' "$head" "$merged" "$tree" "$revalidated_base" "$revalidated_merge" "$registry" "$version" "$remote_digest" >> "$notes"
  printf '\nR01 owner-approved exception: automated browser and actual HAOS field acceptance deferred to manual installation. No production HAOS modified.\n' >> "$notes"
  gh release create "$release_tag" -R "$repo" --target "$merged" --title "DigitalHouses Notify App v$version" --notes-file "$notes"
  test "$(gh api "repos/$repo/git/ref/tags/$release_tag" --jq .object.sha)" = "$merged"
  echo "RELEASE_PASS $release_tag $registry:$tag $remote_digest MERGE=$merged TOTAL_SECONDS=$(($(date +%s)-start)) EVIDENCE=$work"
else
  echo "PILOT_PASS $registry:$tag $remote_digest TOTAL_SECONDS=$(($(date +%s)-start)) EVIDENCE=$work"
fi
