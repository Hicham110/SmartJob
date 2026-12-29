#!/usr/bin/env bash
# Compilation, tests et packaging du système multi-agents JADE (sans Maven : seul le JDK est requis).
#   ./build.sh          compile + jar
#   ./build.sh test     compile + jar + tests JUnit
set -euo pipefail
cd "$(dirname "$0")"

JAVA_RELEASE=${JAVA_RELEASE:-17}
CP="lib/*"
rm -rf build/classes build/test-classes
mkdir -p build/classes build/test-classes

echo "[jade-mas] Compilation des sources…"
javac -encoding UTF-8 --release "$JAVA_RELEASE" -Xlint:unchecked -cp "$CP" -d build/classes \
  $(find src/main/java -name '*.java')

printf 'Manifest-Version: 1.0\nMain-Class: com.smartjob.mas.SmartJobPlatform\nClass-Path: lib/jade-4.6.0.jar lib/commons-codec-1.3.jar\n' > build/MANIFEST.MF
jar cfm build/smartjob-mas.jar build/MANIFEST.MF -C build/classes .
echo "[jade-mas] build/smartjob-mas.jar généré"

if [[ "${1:-}" == "test" ]]; then
  echo "[jade-mas] Compilation et exécution des tests…"
  javac -encoding UTF-8 --release "$JAVA_RELEASE" -cp "build/classes:$CP" -d build/test-classes \
    $(find src/test/java -name '*.java')
  java -cp "build/test-classes:build/classes:$CP" org.junit.runner.JUnitCore \
    com.smartjob.mas.JsonTest com.smartjob.mas.PlatformIntegrationTest
fi
