# Template: Domain context router

## Template variables

- `<DOMAIN_ID>`: stable domain identifier.
- `<DOMAIN_NAME>`: human-readable domain name.

## Deployable body

# <DOMAIN_NAME> Context

Stable domain ID: `<DOMAIN_ID>`

## Purpose

State the durable purpose and boundaries of this domain.

## Routing

Consult the Registry dynamically and resolve one selected project from exact
identity, name, alias, or unique task context. Never load every project in the
domain and never duplicate the Registry's mutable child list here. Load a
dependency only when the task affects a declared shared interface or check.

## In-scope requests

- List durable request patterns that belong to this domain.

## Exclusions

- List request patterns that must route elsewhere or require clarification.
