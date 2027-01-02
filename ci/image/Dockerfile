# Bench image for the CI test jobs: Frappe, ERPNext and HRMS on version-15
# (or version-16, see build.sh), plus the MariaDB client wrapper. Built by build.sh.

FROM frappe/bench:latest

ARG FRAPPE_BRANCH=version-15
# The image's default Python can be newer than phamos supports (<3.14).
# Not named PYTHON_VERSION: frappe/bench sets ENV PYTHON_VERSION, which would
# override a build arg of the same name.
ARG BENCH_PYTHON=3.11
# Apps the AI plan job reads (ai_issue_plan.py). Pinned for version 15; the
# version-16 image only runs tests and leaves them out.
ARG EXTRA_APPS=1
WORKDIR /home/frappe

# Bench with Frappe, ERPNext and HRMS; assets are not needed for tests.
# Without assets.json, rendering web pages fails in bundled_asset().
# --junit-xml-output imports xmlrunner, a Frappe dev dependency the bench image does not ship.
RUN bench init --frappe-branch "$FRAPPE_BRANCH" --python "$BENCH_PYTHON" \
      --skip-redis-config-generation --skip-assets frappe-bench \
 && cd frappe-bench \
 && ./env/bin/python --version | grep -F "Python $BENCH_PYTHON." \
 && bench get-app --branch "$FRAPPE_BRANCH" --skip-assets erpnext \
 && bench get-app --branch "$FRAPPE_BRANCH" --skip-assets hrms \
 && if [ "$EXTRA_APPS" = "1" ]; then \
 git clone --filter=blob:none https://github.com/frappe/payments.git apps/payments \
 && git -C apps/payments checkout --detach aa3516827fe51d5557975b74e574e3bca9a3070d \
 && git clone --filter=blob:none https://github.com/frappe/ecommerce_integrations.git apps/ecommerce_integrations \
 && git -C apps/ecommerce_integrations checkout --detach ba8ac5055fd68a095c6861d72faaa7b24a90a939 \
 && git clone --filter=blob:none https://github.com/The-Commit-Company/raven.git apps/raven \
 && git -C apps/raven checkout --detach 658b938d1363bb0f6f2a8c26b69c111e4f100f0f \
 && git clone --filter=blob:none https://github.com/phamos-eu/HR-Addon.git apps/hr_addon \
 && git -C apps/hr_addon checkout --detach 209694d8bc27577e9de204a6a661c52be0f0cf82 \
 && git clone --filter=blob:none https://github.com/sonalimandarnarkar/phamos-permission-manager.git apps/phamos_permission_manager \
 && git -C apps/phamos_permission_manager checkout --detach 7d30a0c8fe6874458eeafc8a2c745b3eadb55543; fi \
 && mkdir -p sites/assets && echo '{}' > sites/assets/assets.json \
 && bench set-config -g db_host mariadb \
 && bench set-config -g db_port 3306 \
 && bench set-config -g redis_cache redis://redis-cache:6379 \
 && bench set-config -g redis_queue redis://redis-queue:6379 \
 && bench set-config -g redis_socketio redis://redis-queue:6379 \
 && ./env/bin/pip install "unittest-xml-reporting~=3.2.0"

# The MariaDB 11 client in frappe/bench requires TLS. The 10.6 service has no
# certificates, so the client exits with ERROR 2026. bench execs mariadb directly
# and does not pass --skip-ssl, so put a wrapper first on PATH.
RUN mkdir -p /home/frappe/bin \
 && for cmd in mariadb mysql mariadb-dump mysqldump; do \
      real="$(command -v "$cmd" || true)"; \
      [ -n "$real" ] || continue; \
      printf '#!/bin/sh\nexec %s --skip-ssl "$@"\n' "$real" > "/home/frappe/bin/$cmd"; \
      chmod +x "/home/frappe/bin/$cmd"; \
    done \
 && printf '[client]\nskip-ssl\n[mysql]\nskip-ssl\n[mariadb]\nskip-ssl\n' > /home/frappe/.my.cnf \
 && chmod 600 /home/frappe/.my.cnf
ENV PATH=/home/frappe/bin:$PATH

WORKDIR /home/frappe/frappe-bench
