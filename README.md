# Detecting Silent Business-State Corruption in Event-Driven E-Commerce Microservices

Research artifact, version 1.0.0

Author: Vikram Mohanagandhi
Affiliation: Independent Researcher, Illinois, USA

## Overview

This artifact supports an empirical study of detecting
silent business-state corruption in event-driven
e-commerce microservices.

The study evaluates five detector configurations using
a controlled formal experimental campaign and a separate
supplemental simulated external-effect witness campaign.

## Experimental scope

- Formal campaign: 540 trials
- Formal corrupted cases: 360
- Formal correct cases: 180
- Supplemental witness scheduled cases: 90
- Supplemental witness valid cases: 89
- Supplemental corrupted cases: 60
- Supplemental correct cases: 29
- Supplemental excluded cases: 1

The campaigns are reported separately. The supplemental
campaign is not claimed as an independent replication.

## Repository organization

- application/: Java microservices application
- research/: Experimental tooling, detectors and analysis
- witness-study/: Supplemental witness implementation
- provenance/: Integrity and publication records
- docs/: Artifact documentation
- tools/: Public computational replay entry points

## Application requirements

- Java 21
- Maven
- Docker and Docker Compose
- Python, with dependencies specified in the supplied
  requirements files

## Application build

    cd application/order-saga
    mvn -B -DskipTests clean package

## Evidence integrity and verification

The author completed computational replay of all 540
formal trials and reconciliation of all 90 supplemental
witness case records, including the excluded slot.

Across both campaigns, 1,632,464 Kafka payload records
passed Base64 decoding and SHA-256 integrity checks.

Including witness qualification evidence, 1,632,560
Kafka keys were verified as encoded order identifiers.

Targeted differential security screening reported zero
residual findings. Ninety private witness environment
files were excluded from redistribution.

All three evidence archives passed exact file membership
and individual SHA-256 content verification, covering
36,913 archived files.

These checks represent author-side verification.
Independent replication, clean-machine reproduction,
and independent security certification are not claimed.

## Artifact availability

The source repository and evidence archives are
distributed separately.

Evidence archives:

- formal-evidence-v1.0.0.tar.gz
- witness-evidence-v1.0.0.tar.gz
- witness-qualification-v1.0.0.tar.gz

Archive checksums are recorded in
provenance/evidence-archive-checksums.sha256.

See docs/EVIDENCE-DISTRIBUTION.md and
docs/RELEASE-STATUS.md for distribution details,
verification scope and limitations.

The persistent Zenodo DOI will be recorded upon
publication.

## Licensing

Original research software: Apache License 2.0.
Original research datasets: CC BY 4.0.
Third-party components retain their respective licenses.

See the final release license and notice files.

## Citation

See CITATION.cff.


## Computational replay

See [replay instructions](docs/REPRODUCIBILITY.md) and [external dependency scope](docs/THIRD-PARTY.md).
