#!/usr/bin/env bash
# Builds and pushes the image the CI test jobs run in, for version 15 or 16.
#
# Run on an arm64 host (the "hetzner" runner is arm64), after `docker login`
# to the GitLab registry:
#   REGISTRY_IMAGE=<registry>/phamos/phamos bash ci/image/build.sh [15|16]
# Then set the variable printed at the end in .gitlab-ci.yml.
set -euo pipefail

: "${REGISTRY_IMAGE:?Set REGISTRY_IMAGE to the project registry path shown under Deploy > Container Registry}"
IMAGE="$REGISTRY_IMAGE/ci-bench"
VERSION="${1:-15}"
case "$VERSION" in
15) BRANCH=version-15 PYTHON=3.11 EXTRA_APPS=1 VARIABLE=CI_BENCH_TAG ;;
16) BRANCH=version-16 PYTHON=3.14 EXTRA_APPS=0 VARIABLE=CI_BENCH_TAG_V16 ;;
*) echo "Unknown version: $VERSION" >&2; exit 1 ;;
esac
TAG="v$VERSION-$(date +%Y%m%d-%H%M)"
NET=phamos-ci-seed

cd "$(dirname "$0")"

# 1. Bench image. --no-cache so bench init fetches the latest code of the branch.
docker build --pull --no-cache --build-arg FRAPPE_BRANCH="$BRANCH" --build-arg BENCH_PYTHON="$PYTHON" \
	--build-arg EXTRA_APPS="$EXTRA_APPS" -t phamos-ci-bench:base -f Dockerfile .

# 2. Fresh site on the same services as CI, saved to ./out.
rm -rf out && mkdir out && chmod 777 out
docker network create "$NET"
trap 'docker rm -f seed-mariadb seed-redis-cache seed-redis-queue >/dev/null 2>&1 || true; docker network rm "$NET" >/dev/null 2>&1 || true' EXIT
docker run -d --name seed-mariadb --network "$NET" --network-alias mariadb \
	-e MARIADB_ROOT_PASSWORD=root mariadb:10.6 \
	--character-set-server=utf8mb4 --collation-server=utf8mb4_unicode_ci
docker run -d --name seed-redis-cache --network "$NET" --network-alias redis-cache redis:7-alpine
docker run -d --name seed-redis-queue --network "$NET" --network-alias redis-queue redis:7-alpine

# Installing phamos needs the UOM "Hour", the tests need e.g. "Nos" and
# "All Item Groups": master data the ERPNext setup wizard would create.
# Same time zone as the container: without one Frappe assumes Asia/Kolkata.
docker run --rm --network "$NET" -v "$PWD/out:/out" phamos-ci-bench:base bash -euo pipefail -c '
	until mariadb -hmariadb -uroot -proot -e "SELECT 1" >/dev/null 2>&1; do sleep 2; done
	bench new-site test.localhost --db-name test_site --db-password test_site \
		--db-root-password root --mariadb-root-username root --mariadb-root-password root \
		--admin-password admin --mariadb-user-host-login-scope="%"
	bench --site test.localhost install-app erpnext
	bench --site test.localhost install-app hrms
	bench --site test.localhost execute erpnext.setup.setup_wizard.operations.install_fixtures.install --kwargs "{\"country\": \"Germany\"}"
	bench --site test.localhost execute frappe.db.set_single_value --args "[\"System Settings\", \"time_zone\", \"UTC\"]"
	bench --site test.localhost set-config allow_tests true
	mariadb-dump -hmariadb -uroot -proot --single-transaction --routines test_site | gzip > /out/seed.sql.gz
	tar -C sites -czf /out/site.tgz test.localhost
'

# 3. Final image with the saved site, then push.
docker build -t "$IMAGE:$TAG" -f Dockerfile.seed .
docker push "$IMAGE:$TAG"
echo "Pushed $IMAGE:$TAG"
echo "Set $VARIABLE: \"$TAG\" in .gitlab-ci.yml"
