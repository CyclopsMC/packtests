#!/bin/bash
# -U makes a retry re-request artifacts that an earlier attempt cached as missing.
mvn -U dependency:copy-dependencies -f "$1" -DoutputDirectory="$2" -DincludeScope=runtime --settings settings.xml
