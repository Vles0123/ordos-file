#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
swiftc -O -swift-version 5 -module-cache-path "$PWD/CloudModules" CloudGate.swift -o NexusGateway
codesign -s - --force --identifier local.ordosfile.nexus.gate.verified NexusGateway
codesign --verify --strict NexusGateway
./NexusGateway status
