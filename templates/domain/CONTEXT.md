# Template: Domain context router

## Template variables

- `<DOMAIN_ID>`: stable domain identifier.
- `<DOMAIN_NAME>`: human-readable domain name.
- `<PROJECT_ID>`: stable child project identifier.

## Deployable body

# <DOMAIN_NAME> Context

Stable domain ID: `<DOMAIN_ID>`

## Purpose

State the durable purpose of this domain.

## In-scope requests

- List request patterns that belong to this domain.

## Child contexts

| Request | Stable ID | Context |
|---|---|---|
| Requests for the child project | `<PROJECT_ID>` | `../../project-registry/projects/<PROJECT_ID>/CONTEXT.md` |

## Exclusions

List request patterns that must route elsewhere.
