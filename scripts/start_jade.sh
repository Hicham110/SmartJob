#!/usr/bin/env bash
# Démarre la plateforme JADE (9 agents + passerelle HTTP). Option --gui : interface RMA / Sniffer.
set -euo pipefail
source "$(dirname "$0")/common.sh"
cd "$ROOT"
[[ -f jade-mas/build/smartjob-mas.jar ]] || bash jade-mas/build.sh
exec java $JAVA_OPTS -cp "jade-mas/build/smartjob-mas.jar:jade-mas/lib/*" com.smartjob.mas.SmartJobPlatform "$@"
