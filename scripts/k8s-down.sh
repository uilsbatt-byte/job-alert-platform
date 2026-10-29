#!/usr/bin/env bash
# Delete the whole local cluster (including the database volume).
set -euo pipefail
kind delete cluster --name jobalert
