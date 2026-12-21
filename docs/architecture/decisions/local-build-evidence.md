# Local preview evidence

Accepted for the local preview on 2026-12-21.

```mermaid
flowchart LR
  Projects -->|Add new project| Wizard
  Wizard -->|authorize| GitHubApp
  GitHubApp -->|workspace and session bound callback| API
  API -->|user installation grants| RepositoryPicker
  RepositoryPicker -->|repository and branch| Wizard
  Wizard -->|branch| API
  API -->|resolve SHA| GitHub
  GitHub -->|tree and manifest at SHA| API
  API -->|reviewed SHA and plan| Wizard
  Wizard -->|ref and reviewed SHA| Guard
  Guard -->|branch changed| ReviewAgain
  Guard -->|authorized active preview and matching SHA| Archive
  Guard -->|rehearsal only| LocalQueue
  Archive -->|pinned ZIP| Builder
  Builder -->|image ID and loopback mapping| Validate
  Validate -->|accepted evidence| LocalPreview
```

The wizard sends the reviewed SHA. Older API callers without that field receive a build of the commit resolved at dispatch. A project slug belongs to one workspace and cannot select another repository. The API checks project management permission before creating projects or environments. An existing local environment must be an active preview.

The optional builder scopes image tags and container names to deployment UUIDs. Image inspection must succeed and the preview must have a loopback port. The API returns stage summaries because raw build output is controlled by repository authors. A local image ID is distinct from a registry manifest digest. Neither a mapped port nor an image ID proves application health, scan completion or production eligibility.

The default stack provides no Docker socket to the service. Keep real customer builds disabled pending a disposable runtime with cleanup, egress controls, health verification and trusted scan evidence. The local scratch test only exercises OCI export and integrity verification.
