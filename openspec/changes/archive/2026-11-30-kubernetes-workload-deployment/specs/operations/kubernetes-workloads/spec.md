# operations/kubernetes-workloads Specification

## Purpose

Defines the role-separated Kubernetes topology and long-running workload commands for Nexa Migration, API, fixed Reviewer, and Publisher processes.

## ADDED Requirements

### Requirement: Separate role-separated workloads

The system SHALL deploy Migration, API, Reviewer, and Publisher as separate Kubernetes workloads using the same image, with Migrator credentials limited to the Migration Job and Runtime credentials limited to application Pods.

#### Scenario: Apply production topology

- **WHEN** an operator applies the workload manifests
- **THEN** one Migration Job, one API Deployment, a two-Replica Reviewer Deployment, and one Publisher Deployment are defined
- **AND** no application Pod receives Migrator DDL credentials

### Requirement: Migration before application rollout

The system SHALL execute advisory-locked Alembic migrations successfully before API/Reviewer rollout and SHALL fail deployment when migration fails.

#### Scenario: Migration failure

- **WHEN** the Migration Job exits unsuccessfully
- **THEN** rollout stops and application startup does not attempt implicit DDL

### Requirement: Fixed Reviewer lifecycle

The system SHALL run exactly two Reviewer Replicas, register each Pod in PostgreSQL, heartbeat while idle/busy, claim at most one Task at a time, and stop claiming on SIGTERM.

#### Scenario: Two Reviewer Pods

- **WHEN** both Reviewer Pods are ready
- **THEN** two distinct Worker rows are online with recent heartbeats
- **AND** each Pod can claim only one Task

### Requirement: Publisher recovery without approval bypass

The system SHALL run a Publisher workload that recovers stale publication Attempts and SHALL NOT publish Findings that have not been human approved.

#### Scenario: Stale publication recovery

- **WHEN** a publication Attempt exceeds its stale threshold
- **THEN** Publisher invokes the existing recovery service
- **AND** unapproved Findings remain unpublished

### Requirement: Non-root least-privilege Pods

The system SHALL run workloads non-root with dropped capabilities, RuntimeDefault seccomp, no mounted service-account token, and no SQLite PVC or nested container runtime.

#### Scenario: Inspect Pod security

- **WHEN** a Pod is created from the manifests
- **THEN** it uses UID/GID 10001, drops ALL capabilities, and has no `SYS_ADMIN` or unconfined seccomp

### Requirement: Honest infrastructure acceptance

The system SHALL verify Migration, API health, Reviewer registration/heartbeat, and Publisher health independently from real Provider/GHES execution acceptance.

#### Scenario: Missing Provider credentials

- **WHEN** infrastructure is healthy but Provider/GHES credentials are unavailable
- **THEN** the deployment is reported as infrastructure-ready only
- **AND** no mocked Provider result is represented as real Review acceptance
