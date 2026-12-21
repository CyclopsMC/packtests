#!/bin/bash
# Starts a server per Cyclops mod in a pack, with only that mod and its required dependencies.
# Expects the HeadlessMC setup of the mc-server-test action, with a server named mc-server-test in run/.
# Usage: test-minimal-packs.sh <pom.xml> <pack-dir>
set -u
pom=$1
pack=$2
failed=0
passed=0
failed_rows=

for jar in $(python3 .github/scripts/minimal-pack.py list "$pom"); do
  echo "::group::$jar"
  rm -rf run/mods run/world run/logs run/crash-reports
  result=passed
  reason=
  mods=$(python3 .github/scripts/minimal-pack.py assemble "$pack" "$jar" run/mods 2>run/assemble.log)
  assembled=$?
  cat run/assemble.log >&2
  if [ $assembled -ne 0 ]; then
    result='failed to assemble'
    reason=$(tail -n1 run/assemble.log)
  elif ! timeout 600 java -jar headlessmc.jar server launch -eula mc-server-test; then
    result=failed
    # Crash reports lack a trailing newline, which would hide the ::error command below.
    cat run/crash-reports/*.txt 2>/dev/null && echo
    reason=$(cat run/crash-reports/*.txt 2>/dev/null | grep -m1 -E '^[a-zA-Z.$]+(Exception|Error)')
  fi
  if [ "$result" != passed ]; then
    failed=1
    echo "::error title=Minimal pack of $jar $result::${reason:-See the log of this step.}"
    failed_rows+="| $jar | $result | ${mods//$'\n'/, } |"$'\n'
  else
    passed=$((passed + 1))
  fi
  echo "::endgroup::"
done

# Only failures get a summary, so the test report stays near the top of the run page.
if [ $failed -ne 0 ]; then
  {
    echo "### Minimal packs ($pom)"
    echo "| Mod | Result | Mods |"
    echo "| --- | --- | --- |"
    printf '%s' "$failed_rows"
    echo
    echo "$passed other mods passed."
  } >> "$GITHUB_STEP_SUMMARY"
fi
exit $failed
