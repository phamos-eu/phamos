#!/usr/bin/env python3
"""Updates one app on one Frappe Cloud site.

Invoked by .gitlab-ci.yml's deploy_site job. Deploys one commit
of one app to a bench group, moves one site to the new bench and waits for the
result. Exits 0 only when the site has the commit. Lists the merge requests
that go live, because a deploy brings in everything merged since the last one.

Usage: fc_deploy.py --app phamos --site my-site.frappe.cloud
Only that app is updated. Frappe Cloud keeps every other app on its current version.

Needs the CI/CD variables FC_API_KEY, FC_API_SECRET, FC_TEAM, FC_BENCH_GROUP
and FC_SITE_NAME. --app and --site replace FC_APP and FC_SITE_NAME.
Run it with --check to test them without deploying.
With only the key and secret, --list shows the values for the other variables.
In a merge request pipeline, the merge request must be merged; its merge commit is deployed.
With GITLAB_API_TOKEN it also comments the result on those merge requests.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


REQUIRED = ("FC_API_KEY", "FC_API_SECRET", "FC_TEAM", "FC_BENCH_GROUP", "FC_SITE_NAME", "FC_APP")
SITE_UPDATE_JOBS = ("Update Site Migrate", "Update Site Pull")
LIVE_MARKER = "<!-- fc-deploy:live -->"
# The first deploy of a site that is far behind must not comment on every old merge request.
MAX_COMMENTS = 20
# The only servers that may receive the keys. A variable set in "Run pipeline" overrides the
# project's variables, so without this list FC_URL could send the key to any server.
TRUSTED_SERVERS = ("https://cloud.frappe.io", "https://git.phamos.eu", "http://127.0.0.1")


class DeployError(Exception):
    pass


class TemporaryError(DeployError):
    pass


class StillRunningError(DeployError):
    """The time is up, but Frappe Cloud goes on and may still finish the deploy."""


def env(name, default=None):
    return os.environ.get(name) or default


def log(message):
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib would send the key along to the new address."""

    def redirect_request(self, *args):
        return None


def send(request, timeout):
    url = urllib.parse.urlsplit(request.full_url)
    if url.username or f"{url.scheme}://{url.hostname}" not in TRUSTED_SERVERS:
        raise DeployError(f"Not a trusted server: {url.scheme}://{url.hostname}")
    with urllib.request.build_opener(NoRedirect).open(request, timeout=timeout) as response:
        return json.load(response)


def call(method, **params):
    request = urllib.request.Request(
        f"{env('FC_URL', 'https://cloud.frappe.io').rstrip('/')}/api/method/{method}",
        data=json.dumps(params).encode(),
        headers={
            "Authorization": f"Token {env('FC_API_KEY')}:{env('FC_API_SECRET')}",
            # Without a team, Frappe Cloud uses the default team of the key's user.
            **({"X-Press-Team": env("FC_TEAM")} if env("FC_TEAM") else {}),
            "Content-Type": "application/json",
            "Accept": "application/json",
            # Cloudflare blocks the default name of Python's urllib.
            "User-Agent": "fc-deploy/1.0",
        },
    )
    try:
        return send(request, timeout=60).get("message")
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        error = TemporaryError if e.code == 429 or e.code >= 500 else DeployError
        raise error(f"{method} returned HTTP {e.code}: {detail}") from None
    except (OSError, ValueError) as e:
        raise TemporaryError(f"{method} failed: {e}") from None


def wait_for(description, check, timeout, error=DeployError):
    """Run check() until it returns a value. Temporary API errors are retried."""
    log(f"Waiting: {description}")
    deadline = time.monotonic() + timeout
    last_error = ""
    while True:
        try:
            result = check()
            if result:
                return result
        except TemporaryError as e:
            last_error = f" Last error: {e}"
            log(f"Temporary problem, will retry: {e}")
        if time.monotonic() >= deadline:
            raise error(f"Timed out: {description}.{last_error}")
        time.sleep(float(env("FC_POLL_SECONDS", "20")))


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def contains(newer, commit):
    """Return True if the commit `newer` already includes `commit`."""
    if not newer:
        return False
    if git("cat-file", "-e", f"{newer}^{{commit}}").returncode:
        # Merged after this pipeline started, so it is not in the checkout yet.
        git("fetch", "--quiet", "origin", env("CI_MERGE_REQUEST_TARGET_BRANCH_NAME") or env("CI_COMMIT_BRANCH", "HEAD"))
    return git("merge-base", "--is-ancestor", commit, newer).returncode == 0


def list_changes(old, new):
    """Return [(merge request number or None, text)] for old..new, newest first. None if unknown."""
    result = git("log", "--first-parent", "--format=%h%x1f%B%x1e", f"{old}..{new}")
    if not old or result.returncode:
        return None
    changes = []
    for entry in filter(None, map(str.strip, result.stdout.split("\x1e"))):
        short_hash, message = entry.split("\x1f", 1)
        lines = [line for line in message.splitlines() if line.strip()]
        merge_request = re.search(r"^See merge request (\S*)!(\d+)", message, re.MULTILINE)
        if merge_request:
            project, number = merge_request.groups()
            # GitLab writes "Merge branch ...", then the MR title.
            title = lines[1] if lines[0].startswith("Merge branch") and len(lines) > 2 else lines[0]
            # A number from another project must not get a comment here.
            own = project in ("", env("CI_PROJECT_PATH"))
            changes.append((number if own else None, f"!{number} {title}"))
        else:
            changes.append((None, f"{short_hash} {lines[0] if lines else ''}"))
    return changes


def log_changes(changes):
    if changes is None:
        log("Could not list the changes that go live")
        return
    log("Going live:")
    for _, text in changes:
        log(f"  - {text}")


def gitlab(path, payload=None):
    request = urllib.request.Request(
        f"{env('CI_API_V4_URL')}/projects/{env('CI_PROJECT_ID')}{path}",
        data=json.dumps(payload).encode() if payload else None,
        headers={"PRIVATE-TOKEN": env("GITLAB_API_TOKEN"), "Content-Type": "application/json"},
    )
    return send(request, timeout=30)


def can_use_gitlab():
    return all(map(env, ("GITLAB_API_TOKEN", "CI_API_V4_URL", "CI_PROJECT_ID")))


def merged_commit(number):
    """Return the commit that brought the merge request into its target branch."""

    def check():
        try:
            return gitlab(f"/merge_requests/{number}")
        except urllib.error.HTTPError as e:
            error = TemporaryError if e.code == 429 or e.code >= 500 else DeployError
            raise error(f"GitLab returned HTTP {e.code} for !{number}") from None
        except (OSError, ValueError) as e:
            raise TemporaryError(f"GitLab could not be reached: {e}") from None

    mr = wait_for(f"GitLab to return !{number}", check, float(env("FC_GITLAB_TIMEOUT", "300")))
    if mr["state"] != "merged":
        raise DeployError(
            f"!{number} is not merged, so its code cannot be deployed. Nothing was deployed. "
            "Remove the deploy label, run the pipeline again so the tests run, merge, then add the label."
        )
    # The pipeline has the commits of the merge request, but not the merge itself.
    fetched = git("fetch", "--quiet", "origin", mr["target_branch"])
    if fetched.returncode:
        raise DeployError(f"Could not fetch {mr['target_branch']} from GitLab. Nothing was deployed.")
    return mr.get("merge_commit_sha") or mr.get("squash_commit_sha") or mr["sha"]


def comment_result(changes, live=False, still_running=False):
    """Comment the result on the merge requests. A problem here never changes the job result."""
    numbers = list(dict.fromkeys(number for number, _ in changes or [] if number))
    if not numbers:
        return
    if not can_use_gitlab():
        log("GITLAB_API_TOKEN is not set, so the merge requests get no comment")
        return
    if len(numbers) > MAX_COMMENTS:
        log(f"Commenting only on the newest {MAX_COMMENTS} of {len(numbers)} merge requests")
    if live:
        body = f"{LIVE_MARKER}\n✅ **Live on** https://{env('FC_SITE_NAME')}"
    elif still_running:
        body = (
            f"⏳ **Deploy to {env('FC_SITE_NAME')} is taking longer than usual.** It may still go live. "
            "Run the pipeline again later to check."
        )
    else:
        body = f"❌ **Deploy to {env('FC_SITE_NAME')} failed.** This change may not be live yet."
    if env("CI_JOB_URL"):
        body += f"\n\n[Deploy log]({env('CI_JOB_URL')})"
    for number in numbers[:MAX_COMMENTS]:
        notes = f"/merge_requests/{number}/notes"
        try:
            if live and any(LIVE_MARKER in note["body"] for note in gitlab(f"{notes}?per_page=100")):
                continue
            gitlab(notes, {"body": body})
            log(f"Commented on !{number}")
        except (OSError, ValueError, DeployError) as e:
            log(f"Could not comment on !{number}: {e}")


def get_info():
    return call("press.api.bench.deploy_information", name=env("FC_BENCH_GROUP"))


def find(rows, key, value):
    return next((row for row in rows or [] if row.get(key) == value), None)


def get_app(info):
    app = find(info["apps"], "app", env("FC_APP"))
    if not app:
        raise DeployError(f"App {env('FC_APP')} is not on bench group {env('FC_BENCH_GROUP')}")
    return app


def check_branch(app):
    """Stop if the variables point to a bench of another branch, for example production."""
    branch = env("CI_MERGE_REQUEST_TARGET_BRANCH_NAME") or env("CI_COMMIT_BRANCH")
    if app.get("branch") != branch:
        raise DeployError(
            f"This is a deploy for {branch}, but {app['app']} on bench group {env('FC_BENCH_GROUP')} "
            f"uses the branch {app.get('branch')}. Nothing was deployed."
        )


def site_update_jobs():
    jobs = call("press.api.site.jobs", filters={"site": env("FC_SITE_NAME")}, limit_page_length=20)
    return [job for job in jobs or [] if job["job_type"] in SITE_UPDATE_JOBS]


def log_other_apps(info):
    waiting = [app["app"] for app in info["apps"] if app["app"] != env("FC_APP") and app.get("update_available")]
    if waiting:
        log(f"Not updated, although an update is available: {', '.join(waiting)}")


def find_commit(commit):
    """Return (info, release) once Frappe Cloud knows the commit and is not busy.

    When MRs are merged close together, Frappe Cloud may only know the newest commit.
    A newer commit that includes this one is used then. release is None if the bench has it already.
    """

    told = []

    def check():
        info = get_info()
        app = get_app(info)
        check_branch(app)
        if info.get("deploy_in_progress") or info.get("has_running_release_pipeline"):
            if not told:
                log("Another deploy is running, waiting for it to finish")
                told.append(True)
            return None
        if app.get("current_hash") == commit:
            return info, None
        release = find(app.get("releases"), "hash", commit)
        if release:
            return info, release
        if contains(app.get("current_hash"), commit):
            log(f"The bench has newer commit {app['current_hash'][:8]}, which includes this one")
            return info, None
        # Newest first in the list; the oldest match brings in the least extra code.
        for release in reversed(app.get("releases") or []):
            if not release.get("is_yanked") and contains(release["hash"], commit):
                log(f"Using newer commit {release['hash'][:8]}, which includes this one")
                return info, release
        call("press.api.bench.fetch_latest_app_update", name=env("FC_BENCH_GROUP"), app=env("FC_APP"))
        return None

    return wait_for(
        f"Frappe Cloud to find commit {commit[:8]}", check, float(env("FC_COMMIT_TIMEOUT", "1800"))
    )


def wait_for_site(old_jobs, old_bench, old_build, new_build=True):
    last = {"status": "", "time": 0.0, "active": time.monotonic()}

    def log_status(status):
        # A build takes long: log changes, and a sign of life every 5 minutes.
        if status != last["status"] or time.monotonic() - last["time"] >= 300:
            last.update(status=status, time=time.monotonic())
            log(status)

    def check():
        info = get_info()
        build = info.get("last_deploy") or {}
        if build.get("name") != old_build and build.get("status") == "Failure":
            raise DeployError(f"Bench build {build['name']} failed. See the deploy log in Frappe Cloud.")

        job = next((job for job in site_update_jobs() if job["name"] not in old_jobs), None)
        # Right after the start, Frappe Cloud still returns the previous build.
        started = build.get("name") != old_build
        build_status = (build.get("status") if started else "starting") if new_build else "not needed"
        log_status(f"Build: {build_status} | site update: {job['status'] if job else 'not started'}")
        if not job:
            if info.get("deploy_in_progress") or info.get("has_running_release_pipeline"):
                last["active"] = time.monotonic()
            elif time.monotonic() - last["active"] > float(env("FC_IDLE_TIMEOUT", "900")):
                raise DeployError("Frappe Cloud stopped without updating the site. See the deploys in Frappe Cloud.")
            return None
        if job["status"] in ("Failure", "Delivery Failure", "Cancelled"):
            raise DeployError(f"Site update {job['name']} ended with {job['status']}. See the site jobs in Frappe Cloud.")
        # The site is missing from this list while it is updating.
        site = find(info["sites"], "name", env("FC_SITE_NAME"))
        return job["status"] == "Success" and site and site["bench"] != old_bench

    wait_for(
        "bench build and site update", check, float(env("FC_DEPLOY_TIMEOUT", "2700")), StillRunningError
    )


def deploy(commit, changes):
    """Deploy and wait for the result. Sets `changes` to everything that goes live."""
    info, release = find_commit(commit)
    site = find(info["sites"], "name", env("FC_SITE_NAME"))
    if not site:
        raise DeployError(f"Site {env('FC_SITE_NAME')} was not found, or it is not active")
    old_jobs = {job["name"] for job in site_update_jobs()}
    old_build = (info.get("last_deploy") or {}).get("name")

    # The calls that start work are sent once only, so a retry cannot start a second deploy.
    if release:
        app = get_app(info)
        going_live = list_changes(app.get("current_hash"), release["hash"])
        log_changes(going_live)
        changes[:] = going_live or changes
        log_other_apps(info)
        log(f"Deploying only {app['app']} {release['hash'][:8]} and updating {site['name']}")
        call(
            "press.api.bench.deploy_and_update",
            name=env("FC_BENCH_GROUP"),
            apps=[
                {
                    "app": app["app"],
                    "source": app["source"],
                    "release": release["name"],
                    "hash": release["hash"],
                }
            ],
            sites=[site],
        )
        wait_for_site(old_jobs, site["bench"], old_build)
        log(f"Done: {site['name']} is updated and includes {commit[:8]}")
        return

    # The bench has the commit already, for example after an earlier deploy that timed out.
    if call("press.api.site.check_for_updates", name=site["name"]).get("update_available"):
        log("The bench already has this commit, updating only the site")
        call("press.api.site.update", name=site["name"])
        wait_for_site(old_jobs, site["bench"], old_build, new_build=False)
        log(f"Done: {site['name']} is updated and includes {commit[:8]}")
    else:
        log("The site already has this commit. Nothing to do.")


def list_values():
    """Show the teams, bench groups and sites the key can see. Changes nothing."""
    me = call("press.api.account.me")
    log(f"Connection works. The key belongs to {me['user']}")
    print(f"\nFC_TEAM={me['team']}  (the team used now)")
    for team in call("press.api.account.get").get("teams") or []:
        if isinstance(team, dict) and team["name"] != me["team"]:
            print(f"  other team: {team['name']}  {team.get('team_title') or team.get('user')}")
    print("\nFC_BENCH_GROUP:")
    for group in call("press.api.bench.all") or []:
        print(f"  {group['name']}  {group['title']} ({group['version']})")
    print("\nFC_SITE:")
    for site in call("press.api.site.all") or []:
        print(f"  {site['name']}  on {site['group']} ({site['status']})")
    print("\nNothing was deployed.")


def main():
    parser = argparse.ArgumentParser(description="Updates one app on one Frappe Cloud site.")
    parser.add_argument("--app", help="the only app to update, e.g. phamos (default: FC_APP)")
    parser.add_argument("--site", help="the only site to update (default: FC_SITE_NAME)")
    parser.add_argument("--check", action="store_true", help="test the variables, deploy nothing")
    parser.add_argument("--list", action="store_true", help="show teams, bench groups and sites, deploy nothing")
    args = parser.parse_args()
    if args.app:
        os.environ["FC_APP"] = args.app
    if args.site:
        os.environ["FC_SITE_NAME"] = args.site

    if args.list:
        required = ("FC_API_KEY", "FC_API_SECRET")
    else:
        required = REQUIRED if args.check else (*REQUIRED, "CI_COMMIT_SHA")
    missing = [name for name in required if not env(name)]
    if missing:
        raise DeployError(f"Missing variables: {', '.join(missing)}")

    if args.list:
        list_values()
        return

    if args.check:
        info = get_info()
        app = get_app(info)
        if not find(info["sites"], "name", env("FC_SITE_NAME")):
            raise DeployError(f"Site {env('FC_SITE_NAME')} was not found on the bench group")
        log(
            f"Connection works. {app['app']} is on {app.get('current_hash')} "
            f"(branch {app.get('branch')}). Nothing was deployed."
        )
        log_other_apps(info)
        return

    number = env("CI_MERGE_REQUEST_IID")
    if number and not can_use_gitlab():
        raise DeployError("Missing variables: GITLAB_API_TOKEN")
    commit = merged_commit(number) if number else env("CI_COMMIT_SHA")
    # Until the full list is known, a failure is reported on this merge request only.
    changes = [(number, f"!{number}")] if number else list_changes(f"{commit}~1", commit) or []
    try:
        try:
            deploy(commit, changes)
        except (LookupError, TypeError, AttributeError) as e:
            # Report it on the merge requests too, instead of ending with a traceback.
            raise DeployError(f"Unexpected answer from Frappe Cloud: {e!r}") from e
    except DeployError as e:
        comment_result(changes, still_running=isinstance(e, StillRunningError))
        raise
    comment_result(changes, live=True)


if __name__ == "__main__":
    try:
        main()
    except DeployError as e:
        log(f"ERROR: {e}")
        sys.exit(1)
