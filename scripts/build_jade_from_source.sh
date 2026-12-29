#!/usr/bin/env bash
# Reconstruit jade-mas/lib/jade-4.6.0.jar depuis les sources officielles de JADE
# (dépôt miroir du SVN Telecom Italia : https://github.com/enflexit/jade, révision SVN 6869).
# Utile si l'on ne peut pas télécharger le binaire sur https://jade.tilab.com.
# Les modules IIOP (CORBA, retiré du JDK depuis Java 11) et OSGi ne sont pas inclus.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$ROOT/jade-mas/lib"
WORK="$(mktemp -d)"
git clone --quiet https://github.com/enflexit/jade.git "$WORK/jade"
cd "$WORK/jade"
git checkout --quiet f78a2872   # état publié « JADE 4.6.0 » (svn trunk@6869, 2022-11-30)
mkdir -p "$WORK/classes"
find src/jade -name '*.java' | grep -v '/mtp/iiop/\|/osgi/' > "$WORK/sources.txt"
javac -nowarn -encoding ISO-8859-1 --release 11 -cp lib/commons-codec/commons-codec-1.3.jar \
  -d "$WORK/classes" @"$WORK/sources.txt"
(cd src && find jade -type f ! -name '*.java' | grep -v '/mtp/iiop/\|/osgi/' | while read -r f; do
  mkdir -p "$WORK/classes/$(dirname "$f")"; cp "$f" "$WORK/classes/$f"; done)
printf 'Manifest-Version: 1.0\nMain-Class: jade.Boot\nImplementation-Title: JADE\nImplementation-Version: 4.6.0\n\nName: Jade Informations\nSpecification-Version: 4.6.0\nSVN-Revision: 6869\nSVN-Date: 2022/11/30\n' > "$WORK/MANIFEST.MF"
jar cfm "$ROOT/jade-mas/lib/jade-4.6.0.jar" "$WORK/MANIFEST.MF" -C "$WORK/classes" .
cp lib/commons-codec/commons-codec-1.3.jar "$ROOT/jade-mas/lib/"
rm -rf "$WORK"
echo "jade-mas/lib/jade-4.6.0.jar reconstruit"
