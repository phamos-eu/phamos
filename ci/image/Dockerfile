# Bench image for the unit_tests CI job: Frappe, ERPNext and HRMS on
# version-15, plus the MariaDB client wrapper. Built by build.sh.

FROM frappe/bench:latest

ARG FRAPPE_BRANCH=version-15
# The image's default Python can be newer than phamos supports (<3.14).
# Not named PYTHON_VERSION: frappe/bench sets ENV PYTHON_VERSION, which would
# override a build arg of the same name.
ARG BENCH_PYTHON=3.11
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
 && bench get-app --branch develop --skip-assets payments https://github.com/frappe/payments.git \
 && bench get-app --branch develop --skip-assets ecommerce_integrations https://github.com/frappe/ecommerce_integrations.git \
 && bench get-app --branch main --skip-assets raven https://github.com/The-Commit-Company/raven.git \
 && bench get-app --branch version-15 --skip-assets hr_addon https://github.com/phamos-eu/HR-Addon.git \
 && bench get-app --branch develop --skip-assets phamos_permission_manager https://github.com/sonalimandarnarkar/phamos-permission-manager.git \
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
