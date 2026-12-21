#!/bin/bash
# The statewide run on one Google Cloud VM, with nobody at the keyboard. Made
# 2026-12-19 at the team lead's request. Give this file to the VM as its startup
# script, with the bucket name in the instance metadata key b2p-bucket.
#
# What it does, in order:
#   1. waits for three files in gs://BUCKET/inputs/: hb-399-2026.zip,
#      sb-1730-2025.zip and one zip of the FGIO parcels geodatabase (any name that
#      ends in .gdb.zip, or Parcels.zip). With the metadata key b2p-parcels-url (a
#      direct https link to that zip, for example a Dropbox link ending in dl=1) the
#      VM downloads the parcels zip itself and waits for the two bill zips only;
#   2. installs git, make, unzip and uv, clones the code and runs make quick-check;
#   3. runs the whole pipeline on Alachua alone (a short test of every step);
#   4. runs notebooks/statewide_run.ipynb, unchanged, on all 67 counties;
#   5. copies the result zip and the logs to gs://BUCKET/results/ and turns the VM
#      off.
# Every 5 minutes it writes gs://BUCKET/status/status.txt (the step, the last log
# lines, disk and memory). It runs again at each boot and goes on where it stopped,
# so starting a stopped VM is how a stopped run is tried again.
#
# No secret is read or written. Nothing is pushed to GitHub.
set -u
export PATH="/snap/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
# A unit started by systemd-run has no HOME; gcloud keeps its settings there.
export HOME=/root CLOUDSDK_CORE_DISABLE_PROMPTS=1

REPO_URL="https://github.com/GoshtasbSh/shimberg-bill2parcel-housing-challenge.git"
RUN_USER="b2p"
HOME_DIR="/home/${RUN_USER}"
UNIT="b2p-statewide"

meta() { # one instance metadata value, or the default in $2
    local got
    got=$(curl -sf -H "Metadata-Flavor: Google" \
        "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1") || got=""
    echo "${got:-${2:-}}"
}

# ---------------------------------------------------------------- root part
if [ "${1:-}" != "work" ]; then
    if systemctl is-active --quiet "${UNIT}"; then
        echo "${UNIT} is already running."
        exit 0
    fi
    id "${RUN_USER}" >/dev/null 2>&1 || useradd -m -s /bin/bash "${RUN_USER}"
    install -m 0755 "$0" /usr/local/bin/vm_statewide.sh 2>/dev/null \
        || curl -sf -H "Metadata-Flavor: Google" -o /usr/local/bin/vm_statewide.sh \
            "http://metadata.google.internal/computeMetadata/v1/instance/attributes/startup-script"
    chmod 0755 /usr/local/bin/vm_statewide.sh
    export DEBIAN_FRONTEND=noninteractive
    # At first boot Ubuntu's own updates can hold the package lock: wait for it and
    # try again, since without git and make nothing below can run.
    for _ in 1 2 3 4 5 6; do
        apt-get -o DPkg::Lock::Timeout=600 update -q \
            && apt-get -o DPkg::Lock::Timeout=600 install -y -q \
                git make unzip curl ca-certificates python3 \
            && break
        sleep 30
    done
    systemctl reset-failed "${UNIT}" 2>/dev/null
    # Its own unit, so the run does not end when the startup script does.
    # OOMPolicy=continue (2026-12-21): a county fit the kernel kills for memory ends
    # only that command; the run fits that county again alone. The default (stop)
    # ended the whole run on the first kill.
    systemd-run --unit="${UNIT}" --description="Bill2Parcel statewide run" \
        --property=OOMPolicy=continue \
        /bin/bash /usr/local/bin/vm_statewide.sh work
    exit 0
fi

# ---------------------------------------------------------------- the run (root)
BUCKET=$(meta b2p-bucket)
BRANCH=$(meta b2p-branch "claude/relaxed-darwin-jkp2x2")
GIT_NAME=$(meta b2p-git-name "Bill2Parcel statewide run")
GIT_EMAIL=$(meta b2p-git-email "b2p-statewide@localhost")
KEEP_ON=$(meta b2p-keep-on "")  # any value: do not turn the VM off at the end
PARCELS_URL=$(meta b2p-parcels-url "")  # optional: the VM downloads the parcels zip
LOG="/var/log/b2p-statewide.log"
PHASE_FILE="/run/b2p-phase"
exec >>"${LOG}" 2>&1

say() { echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] $*"; }
phase() { echo "$1" >"${PHASE_FILE}"; say "PHASE: $1"; }
as_user() { sudo -u "${RUN_USER}" -H env PATH="${HOME_DIR}/.local/bin:${PATH}" "$@"; }
put() { # copy one file to the bucket; tried 5 times, a failure is logged
    local i
    for i in 1 2 3 4 5; do
        gcloud storage cp --quiet "$1" "gs://${BUCKET}/$2" >/dev/null 2>>"${LOG}" && return 0
        sleep 20
    done
    say "UPLOAD FAILED: $1 is not in gs://${BUCKET}/$2 (it is still on the VM disk)"
    return 1
}

status() { # the page a person reads to see how the run is going
    {
        echo "Bill2Parcel statewide run on $(hostname)"
        echo "written: $(date -u +%Y-%m-%dT%H:%M:%SZ)   step: $(cat "${PHASE_FILE}" 2>/dev/null)"
        echo
        df -h "${HOME_DIR}" | tail -1 | awk '{print "disk: used "$3" of "$2", free "$4}'
        free -g | awk '/^Mem:/ {print "memory: used "$3" GB of "$2" GB"}'
        echo
        for f in "${HOME_DIR}/b2p-test/test.log" "${HOME_DIR}/b2p-work/run.log"; do
            [ -f "$f" ] && { echo "---- last lines of $f"; tail -n 40 "$f"; echo; }
        done
        echo "---- last lines of ${LOG}"
        tail -n 15 "${LOG}"
    } >/run/b2p-status.txt 2>&1
    put /run/b2p-status.txt status/status.txt
    for f in refused_counties.json parcel_counts.json download_report.json; do
        [ -f "${HOME_DIR}/b2p-work/$f" ] && put "${HOME_DIR}/b2p-work/$f" "status/$f"
    done
    return 0
}

finish() { # $1: the final word of the status page
    phase "$1"
    status
    mkdir -p /run/b2p-logs
    tar -czf /run/b2p-logs/logs.tar.gz -C "${HOME_DIR}" \
        $(cd "${HOME_DIR}" && ls -d b2p-work/logs b2p-work/run.log b2p-work/out.ipynb \
            b2p-test/logs b2p-test/test.log 2>/dev/null) 2>/dev/null
    put /run/b2p-logs/logs.tar.gz results/logs.tar.gz
    put "${LOG}" results/vm.log
    [ -n "${STATUS_PID:-}" ] && kill "${STATUS_PID}" 2>/dev/null
    if [ -z "${KEEP_ON}" ]; then
        say "Turning the VM off (the disk and its files are kept)."
        shutdown -h +1
    fi
    exit 0
}

if ! command -v gcloud >/dev/null 2>&1; then
    snap wait system seed.loaded
    for _ in 1 2 3 4 5; do
        snap install google-cloud-cli --classic && break
        sleep 30
    done
fi
if [ -z "${BUCKET}" ]; then
    say "No bucket: set the instance metadata key b2p-bucket."
    exit 1
fi
if ! gcloud storage ls "gs://${BUCKET}/" >/dev/null 2>>"${LOG}"; then
    # Nothing can be reported to a bucket that cannot be read: the reason is in
    # this log (the VM's serial port shows it) and the wait below goes on.
    say "The bucket gs://${BUCKET} cannot be listed yet (see the error above)."
fi
phase "starting"
(while true; do status; sleep 300; done) &
STATUS_PID=$!

# ---- 1. the three input files
phase "waiting for the three input files in gs://${BUCKET}/inputs/"
IN="${HOME_DIR}/inputs"
as_user mkdir -p "${IN}"
while true; do
    listing=$(gcloud storage ls "gs://${BUCKET}/inputs/" 2>/dev/null)
    gdb=$(echo "${listing}" | grep -iE '(\.gdb\.zip|/Parcels\.zip)$' | head -1)
    if echo "${listing}" | grep -q '/hb-399-2026\.zip$' \
        && echo "${listing}" | grep -q '/sb-1730-2025\.zip$' \
        && { [ -n "${gdb}" ] || [ -n "${PARCELS_URL}" ] || [ -d "${HOME_DIR}/bill2parcel/data/Parcels.gdb" ]; }; then
        break
    fi
    sleep 60
done
sleep 120 # a large upload is listed only when it is whole; this is extra margin

# ---- 2. the code
phase "installing the code"
if [ ! -x "${HOME_DIR}/.local/bin/uv" ]; then
    for i in 1 2 3 4 5; do
        as_user bash -c "curl -LsSf https://astral.sh/uv/install.sh | sh" && break
        sleep 30
    done
    [ -x "${HOME_DIR}/.local/bin/uv" ] || finish "FAILED: uv could not be installed"
fi
as_user git config --global user.name "${GIT_NAME}"
as_user git config --global user.email "${GIT_EMAIL}"
if [ ! -d "${HOME_DIR}/bill2parcel/.git" ]; then
    as_user git clone -b "${BRANCH}" "${REPO_URL}" "${HOME_DIR}/bill2parcel" \
        || finish "FAILED: the code could not be cloned"
else
    # 2026-12-20: a VM started again takes the branch's fixes. The download leaves
    # data.lock and layer manifests changed in the clone, so the update is a
    # fast-forward that keeps them (a fix never touches those files); one that
    # cannot fast-forward stops here rather than lose the downloaded state.
    fetched=""
    for _ in 1 2 3 4 5; do
        as_user git -C "${HOME_DIR}/bill2parcel" fetch -q origin "${BRANCH}" \
            && { fetched=yes; break; }
        sleep 30
    done
    [ -n "${fetched}" ] || finish "FAILED: the code could not be fetched from GitHub (git fetch)"
    here=$(as_user git -C "${HOME_DIR}/bill2parcel" rev-parse --abbrev-ref HEAD)
    if [ "${here}" = "${BRANCH}" ]; then
        as_user git -C "${HOME_DIR}/bill2parcel" merge -q --ff-only FETCH_HEAD \
            || finish "FAILED: the code could not be updated to the branch tip (git merge --ff-only)"
    else
        # After the fit the tool works on its own branch (statewide/server-fit); the
        # code there is the code the fit was made with, so it is kept as it is.
        say "On ${here}, not ${BRANCH}: the code is kept as the fit made it."
    fi
    say "code: $(as_user git -C "${HOME_DIR}/bill2parcel" log --oneline -1)"
fi
as_user bash -c "cd ~/bill2parcel && uv sync --frozen && make quick-check" \
    || finish "FAILED: make quick-check"

# ---- the input files into place
phase "copying the input files"
for name in hb-399-2026.zip sb-1730-2025.zip; do
    [ -f "${HOME_DIR}/b2p-work/${name}" ] && continue
    as_user mkdir -p "${HOME_DIR}/b2p-work"
    gcloud storage cp --quiet "gs://${BUCKET}/inputs/${name}" "${IN}/${name}" \
        && install -o "${RUN_USER}" -g "${RUN_USER}" "${IN}/${name}" "${HOME_DIR}/b2p-work/${name}" \
        || finish "FAILED: ${name} could not be copied from the bucket"
done
as_user cp "${HOME_DIR}/bill2parcel/notebooks/statewide_run.ipynb" "${HOME_DIR}/b2p-work/"
GDB="${HOME_DIR}/bill2parcel/data/Parcels.gdb"
if [ ! -d "${GDB}" ]; then
    if [ -n "${gdb}" ]; then
        gcloud storage cp --quiet "${gdb}" "${IN}/parcels.zip" \
            || finish "FAILED: the parcels zip could not be copied from the bucket"
    else
        phase "downloading the parcels zip from b2p-parcels-url"
        curl -fL --retry 5 --retry-delay 30 -o "${IN}/parcels.zip" "${PARCELS_URL}" \
            || finish "FAILED: the parcels zip could not be downloaded from b2p-parcels-url"
    fi
    chown "${RUN_USER}:${RUN_USER}" "${IN}/parcels.zip"
    as_user rm -rf "${IN}/parcels"
    # unzip 6.0 refuses some zips over 4 GB made on a Mac; Python reads them.
    as_user unzip -q -o "${IN}/parcels.zip" -d "${IN}/parcels" \
        || { as_user rm -rf "${IN}/parcels" \
            && as_user python3 -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' \
                "${IN}/parcels.zip" "${IN}/parcels"; } \
        || finish "FAILED: the parcels zip could not be unzipped"
    found=$(find "${IN}/parcels" -type d -name '*.gdb' -not -path '*/__MACOSX/*' | head -1)
    if [ -z "${found}" ]; then
        # A zip of the folder's contents (a Dropbox folder link makes one) has the
        # geodatabase files with no Parcels.gdb folder around them.
        first=$(find "${IN}/parcels" -type f -name '*.gdbtable' -not -path '*/__MACOSX/*' | head -1)
        [ -n "${first}" ] && found=$(dirname "${first}")
    fi
    [ -n "${found}" ] || finish "FAILED: no .gdb folder inside the parcels zip"
    as_user mkdir -p "${HOME_DIR}/bill2parcel/data"
    as_user mv "${found}" "${GDB}"
    rm -rf "${IN}/parcels" "${IN}/parcels.zip"
fi

# ---- 3. Alachua alone: every step once, in about an hour
TEST="${HOME_DIR}/b2p-test"
if [ ! -f "${TEST}/PASSED" ] && [ ! -f "${TEST}/SKIPPED" ]; then
    phase "test run on Alachua only"
    as_user mkdir -p "${TEST}"
    as_user bash -c "cd ~/bill2parcel && uv run --frozen python -I tools/statewide_run.py \
        --work ~/b2p-test --project ~/b2p-work/hb-399-2026.zip \
        --project ~/b2p-work/sb-1730-2025.zip --counties 11 all > ~/b2p-test/test.log 2>&1"
    if grep -q "COMPLETE: every bill" "${TEST}/test.log" \
        && ! grep -q "NOT COMPLETE" "${TEST}/test.log"; then
        as_user touch "${TEST}/PASSED"
    else
        last=$(grep -o '=== [a-z_]* ===' "${TEST}/test.log" | tail -1)
        if [ "${last}" = "=== download ===" ]; then
            # Off the statewide switch the download is stricter than the full run
            # (the exact size of one DOR file), so a stop there does not decide.
            say "The Alachua test stopped at its download; the full run goes on."
            as_user touch "${TEST}/SKIPPED"
        else
            finish "FAILED: the Alachua test stopped at ${last:-its start}; the full run was not started"
        fi
    fi
fi
if [ -n "$(as_user git -C "${HOME_DIR}/bill2parcel" status --porcelain --untracked-files=all | grep -v '^?? docs/')" ]; then
    say "Uncommitted files in the repository:"
    as_user git -C "${HOME_DIR}/bill2parcel" status --short
fi

# ---- 4. all 67 counties, from the unchanged notebook; a stop is tried again
WORK="${HOME_DIR}/b2p-work"
for attempt in 1 2 3; do
    phase "full run, all 67 counties (attempt ${attempt} of 3)"
    # An API or run child left by a stopped attempt would hold the port and the
    # project files: nothing of the run user may be alive when an attempt starts.
    pkill -KILL -u "${RUN_USER}" 2>/dev/null && sleep 5
    as_user bash -c "cd ~/b2p-work && uv run --frozen --project ~/bill2parcel \
        --with papermill --with ipykernel papermill statewide_run.ipynb out.ipynb \
        --log-output --no-progress-bar >> run.log 2>&1"
    if [ -f "${WORK}/bill2parcel-statewide-json.zip" ] \
        && tail -n 400 "${WORK}/run.log" | grep -q "COMPLETE: every bill"; then
        break
    fi
    say "The full run stopped (attempt ${attempt}); see run.log."
    status
    [ "${attempt}" = 3 ] || sleep 600
done

# ---- 5. the result
if [ ! -f "${WORK}/bill2parcel-statewide-json.zip" ] && [ -f "${WORK}/runs.json" ]; then
    # A bill failed, so the notebook stopped before its last step: write the zip of
    # what was made (the tool lists what is missing in it).
    phase "writing the zip of the finished results"
    as_user bash -c "cd ~/bill2parcel && uv run --frozen python -I tools/statewide_run.py \
        --work ~/b2p-work --project ~/b2p-work/hb-399-2026.zip \
        --project ~/b2p-work/sb-1730-2025.zip --no-download write_json >> ~/b2p-work/run.log 2>&1"
fi
phase "copying the result to the bucket"
UPLOADED=yes
if [ -f "${WORK}/bill2parcel-statewide-json.zip" ]; then
    put "${WORK}/bill2parcel-statewide-json.zip" results/bill2parcel-statewide-json.zip \
        || UPLOADED=""
    for f in results_by_county.csv results_by_place.csv summary.json refused_counties.json; do
        [ -f "${WORK}/$f" ] && put "${WORK}/$f" "results/$f"
    done
fi
if [ -z "${UPLOADED}" ]; then
    finish "STOPPED: the result zip is made but could not be copied to the bucket; it is on the VM disk at ${WORK}/bill2parcel-statewide-json.zip. Start the VM again to try again."
fi
if tail -n 400 "${WORK}/run.log" | grep -q "COMPLETE: every bill"; then
    left=$(tail -n 400 "${WORK}/run.log" | grep -o "LEFT OUT of the fit: [0-9]* counties" | tail -1)
    finish "DONE: COMPLETE${left:+ (${left}; see refused_counties.json)}. The result is gs://${BUCKET}/results/bill2parcel-statewide-json.zip"
fi
finish "STOPPED: NOT COMPLETE after 3 attempts; read status.txt. Start the VM again to try again."
