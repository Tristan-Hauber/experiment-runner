# Experiment Runner — Living Specification

**Specification revision:** 0.9  
**Last updated:** 2026-12-21  
**Review status:** Sections 1–12 confirmed (including all subdivisions). Foundational specification review complete.  
**Document status:** Living project-design specification; not a software release or final v1.0 acceptance contract.

## About this document

This document records the project's confirmed conceptual and architectural decisions, together with their rationale and explicitly deferred design questions. It supersedes earlier proposals where those proposals conflict with the confirmed decisions recorded here. Examples illustrate intended behaviour; they do not prescribe a file format, class hierarchy, command syntax or implementation.

The full project vision, the scope required for the v1.0 release, the order of development and the scope of the current point version are distinct. The full vision should guide design, but not every capability in the vision must be delivered by v1.0. The approved v1.0 scope and flexible roadmap are in Section 12. A simple or hard-coded implementation is acceptable initially when it delivers useful behaviour and leaves a reasonable path towards the broader design.

The runner is intended to become a public, open-source repository, accepting vetted outside contributions. Important decisions and interfaces should therefore be documented independently of private conversations. The licence, contribution policies and detailed governance are not yet decided.

The specification revision above is independent of the experiment runner's software version.

---

## 1. Purpose and scope — confirmed

### 1.1 General-purpose runner

Execute and compare configurations of processes, including ordinary programs, scripts, deterministic algorithms, AI models, agents and agent harnesses. The runner is not restricted to AI, code reviews, software development or Git repositories. Non-agent applications are first-class use cases.

### 1.2 Empirical improvement

Determine which configurations produce better outcomes through evidence about quality, reliability, time and cost. The runner should support defensible conclusions about which configurations work better and under what circumstances, rather than merely recording that an invocation succeeded.

### 1.3 Incremental operational usefulness

Develop the runner through small, independently useful increments. Each new feature should be scoped so useful functionality becomes available before the full feature is complete. Break large features into smaller increments that can be integrated, tested and used during ordinary work.

This is a requirement for planning usable development milestones, not a requirement that every intermediate edit or commit be an independently released feature.

### 1.4 Autonomous compatibility

Support future systems that independently discover improvement opportunities, formulate hypotheses, design experiments and evaluate changes. The runner provides the experimental and execution machinery; it need not itself make all the intelligent decisions involved in autonomous improvement.

### 1.5 Independence

Avoid unnecessary dependence on any particular model, provider, harness, programming language or workflow.

### 1.6 Execution and experimentation

Distinguish two independently useful objectives:

- **Execution:** Invoke a configured process and preserve what happened.
- **Experimentation:** Organise executions and evaluate their outcomes to investigate hypotheses or assess performance.

Execution does not require experimentation. The system must be useful for ordinary independent executions even before its experimental machinery is complete.

### 1.7 Experimentation engine and caller-owned data

The experiment runner is a general-purpose experimentation engine that may be used independently or integrated into other systems. Experimental data and evidence belong to the caller rather than the engine. The engine provides capabilities for managing, preserving and accessing that data without unnecessarily coupling it to a particular application, workflow or storage location.

Distinguish the caller that establishes experiments and owns their data, the runner that fulfils experimental and preservation requirements, and the experimental subject whose behaviour is being investigated. Caller ownership does not grant experimental subjects unrestricted access to or modification of their evidence; the evidence-access and integrity requirements in Sections 5A–5C remain applicable.

Callers should remain able to access their accumulated evidence independently of continuing to use the runner. A caller may maintain evidence across repositories or projects, or keep separate collections. Neither arrangement is imposed by the engine. Standalone use and integration into external systems are supported directions; a comprehensive public library API, service, graphical interface or distributed storage system is not required immediately. Avoid unnecessary coupling of core capabilities to the CLI or a particular evidence directory. Initially, a caller-selectable data location may suffice.

---

## 2A. Execution, experiments and trial protocols — confirmed

### 2A.1 Execution

An execution is an invocation of a process using a resolved configuration and applicable input. It can run independently or be initiated as part of a trial.

A standalone execution can supply its own configuration and input without creating an experiment, trial or artificial variant structure.

Configuration describes what runs and how it runs. Input describes what is supplied to it. They are conceptually distinct, even if an implementation or executor represents or transports them together.

### 2A.2 Experiment

An experiment defines:

- Shared configuration: the conditions genuinely common across its variants.
- Variant configurations: the complementary configuration parts defining the alternatives or conditions under investigation.
- Trial protocol: the method governing the selection of inputs, assignment of variants, organisation of executions and progression of trials.
- Evaluation configuration: the fixed configuration governing how outcomes are measured, assessed or compared.

An experiment organises trials to investigate hypotheses or evaluate outcomes. It need not be a two-arm comparison, and experimentation is not restricted to competitions or comparisons. A single-configuration repeated-measurement experiment is also valid.

The shared configuration, variant configuration versions, trial protocol definition and evaluation configuration are fixed for the experiment. Decisions made under the protocol, selected inputs, execution outcomes and protocol state can vary as trials proceed. Changes to the fixed definitions must not silently alter the interpretation of existing evidence; a changed definition should be versioned or separated from the earlier experimental results.

### 2A.3 Trial

A trial is an instance of an experiment's trial protocol. It belongs to an experiment and organises one or more executions, recording their assignments, inputs, relationships and outcomes as applicable.

A trial is not necessarily a variant, nor necessarily a single execution. For example, a trial could contain one execution in a reliability study, two executions in a matched-pair experiment, or several executions in a competition. The protocol determines these relationships.

### 2A.4 Trial protocol

**Trial protocol** is the agreed term. It is a defined, versioned method for running an experiment, selecting inputs, assigning variants, organising executions and managing trial progression. It combines the flexibility of an experimental design with sufficiently precise, configurable rules to support rigorous and inspectable operation.

The runner implements or invokes the protocol. The protocol may have evolving state, such as an open pair awaiting another appropriate input, without changing its fixed definition.

The detailed protocol interface, data structures, scheduling algorithms and extension mechanisms are deferred until the relevant implementation stages. The initial implementation may support only a small number of concrete, hard-coded methodologies.

Possible future methodologies include repeated measurements, online matched pairs, multi-arm comparisons, competitions and multi-stage trials. These examples are not commitments to deliver each methodology by v1.0.

### 2A.5 Configuration and input resolution

When a trial initiates an execution, the experiment runner prefills its configuration and input:

- The execution configuration is resolved from the experiment's shared configuration and the selected variant's complementary configuration parts, as defined in Section 3A.
- The input is selected or supplied by the runner according to the applicable trial protocol.

A standalone execution instead supplies its configuration and input independently of an experiment.

The conceptual relationships are:

```text
Experiment
  ├── Shared configuration
  ├── Variant configurations
  ├── Trial protocol
  ├── Evaluation configuration
  └── Trials
        └── One or more executions (resolved configuration + input)

Standalone execution (independent configuration + input)
```

Configurations and inputs can include commands, files, instructions, parameters, environment settings, structured data and other information. They are not necessarily text and must not be assumed to combine through concatenation.

### 2A.6 Evaluation

An experiment's fixed evaluation configuration determines how its outcomes are measured, assessed or compared. Evaluation may be deterministic, human-led, agent-based or a combination. Evaluation is conceptually distinct from the configuration of the process being evaluated.

The evaluation configuration actually used should be retained so a later reader can interpret the results. Do not silently change evaluation criteria midway through an experiment.

**Deferred:** detailed evaluation mechanisms, metrics, aggregation, stopping rules and evaluation interfaces will be reviewed separately.

---

## 2B. Identities, inputs and external context — confirmed

### 2B.1 Execution and run

**Execution** is the formal term. **Run** is an informal synonym for the same concept; it is not an additional entity in the data model. Natural user-facing terminology such as a `run` command is acceptable.

An execution has its own identity and evidence. A fresh invocation after failure or interruption is another execution, although relationships between invocations can be recorded. The runner need not represent every internal process or sub-agent invocation as a separate runner execution.

### 2B.2 Session

A session is a bounded or resumable activity context, such as a terminal context, an agent conversation or an execution provider's session.

Session identities and relationships may be recorded as optional metadata where useful. The runner does not need to impose its own session lifecycle on every process. Experiments, trials and executions need not be restricted to a single session.

**Deferred:** further session semantics, management and resumption behaviour. No first-class runner-managed session system is required by this decision.

### 2B.3 Input

An input is information or data supplied to an execution. An input can be reused across multiple executions, trials and experiments.

The runner should retain enough information to identify the actual inputs used, including their contents or versions where applicable. It should be possible to establish when executions received equivalent inputs, rather than inferring equivalence merely from a common external label.

The input identification, representation, registration and storage mechanisms are not yet specified.

### 2B.4 Tasks and other external context

A task is a domain-specific concept describing what is to be accomplished or investigated. It is distinct from the actual input supplied to an execution. The same external task may give rise to different inputs, or the same input may be reused to investigate that task across multiple executions, trials or experiments.

Tasks, datasets, issues, scenarios, challenges and similar concepts remain external to the runner's core model. The runner links executions to inputs rather than requiring a task-to-execution relationship or a task registry. It imposes no cardinality restriction on external tasks.

Optional external references and metadata can associate related inputs or identify the domain context without requiring the runner to manage the referenced objects. The detailed design of this metadata is deferred.

**Rationale:** The same core abstraction should accommodate a repository snapshot for a code review, an array for a sorting algorithm, an objective and constraints for an optimisation problem, or initial conditions for a simulation. The runner need not understand the domain-specific meaning of those inputs.

---

## 3A. Configuration composition and validation — confirmed

### 3A.1 Configuration scope

A configuration defines what process is executed and how it operates. The long-term aim is to allow configuration of any supported aspect of an execution.

Illustrative categories include:

| Category | Examples |
| --- | --- |
| Executable | Program, script, agent or harness |
| Execution parameters | Arguments, seeds, timeouts |
| Model | Provider, model, reasoning effort |
| Instructions | Prompts, instruction files, skills |
| Environment | Environment variables, dependencies, working directory |
| Capabilities | Tools, permissions, sandbox restrictions |
| Resources | Compute, memory, token or financial budgets |

These examples do not mandate that every category be supported by v1.0 or by every executor. A configuration does not have to include irrelevant categories.

### 3A.2 Representation

Use a small common configuration schema that supports multiple complementary configuration parts and executor-specific settings. The core should not have to understand every possible provider-specific capability.

Configuration parts may be incomplete in isolation. Their purpose is to contribute information towards a complete execution configuration.

### 3A.3 Complementary parts, not overrides

The shared configuration of an experiment represents actual commonality across every variant. Each variant contributes additional information needed to form its execution configuration. Variants do not override shared settings.

If a setting differs between variants, the varying value belongs in their variant-specific configuration rather than in the shared configuration. For example:

| Configuration part | Executor | Effort | Model | Instruction contributions |
| --- | --- | --- | --- | --- |
| Shared | Codex | Low | — | A, B |
| Variant 1 | — | — | Sol 6.1 | C |
| Variant 2 | — | — | Sol 6.2 | D |
| Resolved 1 | Codex | Low | Sol 6.1 | A, B, C |
| Resolved 2 | Codex | Low | Sol 6.2 | A, B, D |

The example is illustrative; it does not prescribe the ordering or concatenation semantics for all instruction types.

Composition semantics can differ across configuration elements:

- Exclusive elements permit one selection where the executor supports only one value.
- Composable elements permit complementary contributions, such as distinct environment-variable keys or compatible instruction components.
- Required elements must be present or otherwise validly satisfied in the resolved configuration. Requirements may apply to exclusive or composable elements.

Conflicting definitions are rejected rather than silently overwritten. The presence of the same broad category in multiple parts need not be a conflict if those contributions are compatible.

### 3A.4 Validation and inspectability

Compose the parts and validate the complete resolved configuration against applicable completeness, conflict and compatibility requirements before execution. Requirements can depend on the selected executor or other settings. Not every executor has the same requirements.

Where possible, validate all of an experiment's variant combinations before beginning trials, rather than discovering an invalid configuration midway through an experiment. Unsupported or conflicting configurations should be rejected with an explanation.

The resolved configuration and its contributing parts must be identifiable, inspectable and preserved as evidence. The exact composition rules must be predictable.

### 3A.5 Rationale and deferred design

A baseline-with-overrides approach can be convenient during configuration development but allows a supposedly shared setting to differ among variants. Complementary parts make actual commonality explicit, reduce hidden differences and simplify experimental composition. A trade-off is that adding a substantially different variant may require restructuring the experiment's shared and variant parts. Since experiment definitions are fixed, this is an acceptable cost.

A future configuration-authoring tool might allow users to create a new configuration by modifying an existing one. This is not the same as permitting a variant to override the shared part of an experiment, and no such authoring feature is currently committed.

**Deferred:** exact schema, composition and ordering rules, storage formats, executor-specific validation mechanisms and any configuration-authoring conveniences.

---

## 3B. Configuration identity, versioning, immutability and reuse — confirmed

### 3B.1 Named configuration identity

A configuration is a named identity with versioned content. Each created version is immutable; changing its definition requires a new version. An editable draft may exist before a version is created.

Configuration parts as well as complete configurations may have named, versioned definitions.

### 3B.2 Ephemeral configurations

A standalone execution need not create or register a formal named configuration before use. It may supply ephemeral configuration information directly.

Ephemeral does not mean unrecorded: the actual configuration used must still be preserved in the execution evidence. Ephemeral configurations may later be saved as named configurations if useful.

### 3B.3 Absolute definitions and ancestry

Initially, each immutable configuration version has an absolute definition of its own contents. It does not depend on a chain of modifications to older versions to resolve.

An absolute configuration part may still be incomplete as an execution configuration: it is complete as a definition of that part, not necessarily sufficient to execute on its own.

Versions may retain ancestry metadata identifying the configuration or configurations from which they were derived, without depending on those references for resolution. This preserves the possibility of studying alternative configuration lineages.

**Rationale:** Absolute definitions are easier to inspect, validate and resolve independently, at the cost of some repetition. Incremental definitions can be considered later if justified. Creating a version by editing a previous definition can remain an authoring convenience without changing the stored representation.

### 3B.4 Pinned references and reuse

Reuse configuration parts and complete configurations through pinned version references in experiments. Creating another version of a configuration must not change any ongoing experiment's resolved configuration.

Standalone executions may resolve an unpinned reference for convenience, provided the actual version used is recorded.

Version identifiers and reference syntax are not prescribed. The immutability and pinning guarantees, rather than a particular registry or identifier format, are the essential requirements.

### 3B.5 Dependency integrity

Immutability must extend to referenced configuration content wherever practicable, not just the configuration declaration. For example, an immutable configuration referring to an instruction file must not silently change meaning because the file was edited.

Possible mechanisms include pinned revisions, copied content or content-addressed storage. The mechanism is deferred. External dependencies that are mutable or cannot be verified must be identified; a pinned model name does not guarantee an externally hosted model remains unchanged.

### 3B.6 Resolved and effective configuration

Distinguish the **resolved configuration** (the intended settings resulting from composition) from the **effective configuration** (the settings the executor actually uses, including externally supplied defaults where observable).

Preserve both where possible, and identify what could not be established. Do not imply complete reproducibility when external defaults, provider behaviour or dependencies cannot be verified.

**Deferred:** registries, version identifiers, content storage and dependency capture mechanisms, authoring tools, and any future incremental-definition or inheritance system.

---

## 4A. Execution mechanisms and extensibility — confirmed

### 4A.1 Generic execution first

Executors should initially be run generically. A generic process-execution mechanism should support ordinary commands, scripts, programs and externally provided harnesses without requiring a dedicated adapter for each one.

Specialised adapters are optional enhancements introduced later when meaningful integration benefits justify them. Examples include collecting provider-specific settings, session records, approval decisions or resource measurements. Specialised capabilities must not become requirements for every execution.

### 4A.2 Separation of responsibilities

The runner core resolves configuration, supplies input, coordinates execution and preserves available evidence. The process being executed owns its own behaviour, algorithms and internal orchestration.

A multi-agent harness may be treated as a single executed process. The runner need not orchestrate its internal agents merely because it executes that harness. Where available, internal evidence may still be collected.

The generic mechanism must not depend on domain-specific notions such as a code-review verdict. Domain-specific integration or evaluation belongs outside the generic core.

### 4A.3 Execution capabilities

Fundamental execution capabilities are receiving configuration and input, initiating execution, determining and reporting the process outcome, collecting available output and evidence, and identifying unsupported configuration or capabilities.

Different executors may expose different additional capabilities. Live progress, resumption, provider-specific resource measurements and interactive communication are optional or potential future capabilities; interruption/cancellation is desirable. These are not universal prerequisites for an otherwise useful executor, nor are they all commitments for v1.0.

Distinguish execution outcome from evaluation of the work performed. A process exiting successfully does not by itself establish that its domain-specific objective was achieved.

### 4A.4 Extension system

Begin with the lowest practical complexity: generic execution and simple, directly supported integrations when needed. The extension system should grow over time based on actual requirements, including potential contributions from outside developers.

A documented integration interface, independently installed plugins or external execution services may become appropriate later. The initial architecture should leave room for additions, but a sophisticated plugin API is not required now.

**Deferred:** concrete executor interfaces, capability discovery, adapter implementation, extension packaging and public plugin contracts.

---

## 4B. Execution environments, workspaces and isolation — confirmed

### 4B.1 Environment and workspace

An **execution environment** describes the broader conditions in which a process executes, including the operating system, installed software, dependencies, environment variables, permissions, services and available resources.

A **workspace** is the filesystem location and associated contents in which a process operates. A workspace may be part of the environment, but the two concepts are distinct. Access to a workspace does not imply access to system services or other resources.

An execution need not require the runner to prepare or manage a workspace or environment. The runner may use existing environments or prepare environments where supported.

### 4B.2 Configurable workspace preparation

Workspace preparation is configurable and independent of the type of process being executed. Possible arrangements include:

- **Existing workspace:** operate in a supplied directory, where changes may persist.
- **Snapshot workspace:** construct a separate workspace from an existing state, with changes to the snapshot independent of the original files under the intended isolation.
- **Fresh workspace:** create an initially empty or otherwise prepared directory.
- **Unmanaged workspace:** execute without the runner explicitly preparing or managing a workspace.

These arrangements describe the intended behaviour, not a commitment to implement every mode in a particular software release.

### 4B.3 Configurable isolation

The runner should provide or coordinate isolation mechanisms appropriate to the configured execution requirements, where supported. Distinguish workspace isolation, repository metadata isolation, process isolation, permission isolation and experimental isolation (preventing unintended state transfer between executions).

The runner must distinguish protection requested from protection actually provided and must not claim protections that the environment does not enforce. An independent Git clone, for example, reduces shared file and Git-metadata risks but does not prevent an unsandboxed process from accessing the original repository or other system resources.

Containers, virtual machines and remote execution environments are possible future mechanisms, not requirements for the initial releases.

### 4B.4 Git workspaces and snapshots

Git is a supported workspace mechanism, not a fundamental dependency of the runner. Support committed repository states and snapshots of uncommitted working trees.

A full-working-tree snapshot includes the current contents of tracked files (combining staged and unstaged changes into the actual working-tree state), tracked deletions and non-ignored untracked files. Ignored untracked files are excluded. Snapshot preparation must not modify the original repository's branch, HEAD, index, working files or other original Git state.

A partly staged file is therefore captured in its working-tree state, not its index state. Finer-grained selection, including staged-only snapshots or individual hunks, is outside the agreed v1.0 snapshot scope and may be explicitly reconsidered later. Separate branches or worktrees can isolate unrelated work in the meantime.

The existing isolated-clone and temporary-commit technique is an implementation choice, not a permanent architectural requirement. The essential behaviour is an accurate representation of the intended state with the configured isolation. The review comparison base is distinct from the captured execution state.

### 4B.5 Workspace retention and cleanup

Workspace retention is configurable. Managed workspaces may be retained or cleaned up according to configured policies, for example immediate cleanup after execution, retention on failure or retention until explicitly released.

Workspace cleanup and output preservation are separate responsibilities. Required outputs and evidence must be preserved before destructive cleanup. This includes workspaces whose modifications are themselves intended execution outputs. The current review workflow may continue deleting temporary workspaces once required evidence has been collected.

**Deferred:** exact retention policies, lifecycle interfaces and artifact preservation mechanisms. Evidence and artifacts will be reviewed in Section 5.

### 4B.6 Configuration versus input

Configuration determines **how** the environment and workspace are prepared, including the preparation mechanism and isolation policy. Input supplies the particular data or state **from which** they are prepared.

For example, a configuration might specify Codex, an isolated Git snapshot and workspace-write permissions; an input might supply the repository location, repository revision or working-tree state, and comparison base.

This permits reuse of a configuration across different repositories, datasets and scenarios, and allows experiments to vary workspace or environment preparation while keeping input constant.

**Deferred:** detailed environment and workspace interfaces, concrete isolation and retention implementations, and which mechanisms are required for each software version.

---

## 4C. Execution lifecycle — confirmed

### 4C.1 Lifecycle responsibilities

An execution includes preparation, launch, active execution, finalisation and applicable cleanup. Preparation resolves and validates configuration, input and environment; finalisation collects results, artifacts and evidence. These are conceptual responsibilities, not prescribed implementation structures or persisted states.

### 4C.2 Distinct outcomes

Distinguish the process outcome (what happened to the executed process), the runner's operational outcome (whether it fulfilled its responsibilities) and the evaluation outcome (how well the work met its objectives). A successful process exit does not establish task correctness; a collection failure does not imply process failure. Preserve partial results and report uncertainty where an outcome cannot be established.

### 4C.3 Failures, retries and substitutions

Preserve available evidence of failed, interrupted and incomplete executions. Do not silently discard unsuccessful attempts. A fresh invocation constitutes a distinct execution, including a retry or fallback; record relationships where applicable without overwriting the earlier attempt. The initial behaviour of recording a failure and stopping is sufficient.

### 4C.4 Recovery and orchestration responsibilities

Distinguish recovery within the executed process from runner-managed orchestration that initiates another execution.

- **Execution configuration:** governs the behaviour of an individual execution, including controllable internal recovery settings.
- **Standalone caller or orchestration policy:** determines whether further standalone executions should occur.
- **Trial protocol:** determines permissible experimental retries, repetitions and substitutions. An execution mechanism must not independently introduce additional experimental executions contrary to the protocol.
- **Evaluation configuration:** determines how all attempts, failures, substitutions, costs and outcomes contribute to evaluation.

Recovery policies should be explicit and configurable where supported. Internal process recovery is part of the behaviour being evaluated. Preserve each distinct execution's evidence.

**Deferred:** automated recovery, detailed continuation and session semantics, checkpointing, persistent queues, restart recovery and exact outcome/status representations. No sophisticated recovery mechanism is required initially.

---

## 5A. Evidence scope and collection — confirmed

### 5A.1 Purpose and comprehensiveness

Evidence preservation supports reproducibility, evaluation, retrospective investigation, learning, search, hypothesis generation and autonomous improvement, including investigations not anticipated when the evidence was generated.

Comprehensive, persistent evidence collection is a fundamental human-set design requirement. Evidence should be captured throughout supported activities and at as many stages as reasonably practical, subject to privacy, security and resource constraints.

Preserve original available evidence as close to its source as practicable. Where original evidence is transient, collection mechanisms should account for its potential disappearance.

### 5A.2 Scope, generality and sources

Evidence collection supports standalone executions, trials and experiments, including successful, failed, interrupted, incomplete and pilot executions.

Evidence collection must not be unnecessarily restricted by predefined categories, currently anticipated hypotheses or existing evaluation methods. Evidence may originate from any supported source without requiring the runner core to understand its domain-specific meaning.

Illustrative sources and categories include resolved and effective configuration, input, environment, process activity, lifecycle events, resource consumption, outputs, interventions, deviations, evaluations and collection activity; runner records, process logs, adapters, independent collectors, human or agent reports and evaluators. These are examples, not an exhaustive taxonomy.

### 5A.3 Accessibility and separation of responsibilities

Preserve rich textual, structured and non-textual evidence suitable for both intelligent agents and deterministic computational methods. Evidence should support selective retrieval without requiring entire historical records to be loaded.

Evidence preservation, retrieval, consolidation, interpretation and application are distinct capabilities. Derived representations must not unnecessarily replace original evidence. The runner provides preservation and access capabilities without requiring a particular external learning system or prescribing how intelligence uses them.

Evidence preservation is independent of evidence access granted to an executed process. Restricting an experimental subject's access to historical evidence does not inherently restrict the runner's collection of evidence about that subject. For example, memory-enabled and memory-disabled agents can both have their execution transcripts preserved.

### 5A.4 Integrity, provenance and collection limitations

Preserve evidence origins, collection methods and relevant relationships. Distinguish direct observations, reported claims and inferred relationships. Corrections must not silently erase historical evidence.

Missing evidence, unsupported collection capabilities and collection failures must remain distinguishable from the absence of observed activity. Collection activity itself can be evidence.

### 5A.5 Protected requirements and adaptability

Fundamental evidence and integrity requirements must be capable of protection against inappropriate modification by the systems being evaluated. Collection mechanisms may themselves be evaluated and improved, subject to applicable requirements. Particular storage, retrieval, memory and learning architectures are not prescribed.

**Rationale:** The Bitter Lesson discussion, including the Hatchery agent-memory and Microsoft Freehand research and the supplied audit of the existing learning system, motivates preserving original experience, providing general-purpose capabilities and avoiding unnecessary prescriptions about how to use them. It does not establish that a particular memory architecture is universally optimal. The audit and research findings were considered as supplied context, not independently validated in this design review.

**Deferred:** exact minimum/protected evidence set, collection policies and mechanisms, concrete retrieval interfaces, storage and retention arrangements, and enforcement mechanisms. No mandatory memory hierarchy, observation cadence, vector store, or learning workflow is established by this section.

---

## 5B. Evidence representation and integrity — confirmed

### 5B.1 Common metadata with flexible content

Evidence supports flexible content formats alongside sufficient common metadata for identification, management, retrieval and provenance. The runner must not require all evidence content to conform to a predefined domain-specific schema.

Illustrative metadata includes identity, source, associated execution/trial/experiment where applicable, occurrence and collection times where known, format and provenance relationships. Content may include text, structured data, media, binary artifacts, time series or domain-specific data. These examples do not prescribe a schema.

### 5B.2 Derivation and coexistence

Derived evidence should identify its supporting evidence and derivation method where practicable. Multiple derived representations and interpretations may coexist. Original evidence must not be overwritten by an interpretation or a derived representation.

### 5B.3 Historical integrity, corrections and supersession

Recorded original evidence and consequential authoritative historical records should not be silently modified or overwritten. Corrections and superseding records should preserve the historical relationship, so historical and corrected views can coexist.

Initially, complete immutable records with simple references to corrections or superseding records should suffice. Do not build a diff system or elaborate version-control mechanism before practical needs justify it.

### 5B.4 Operational representations

Mutable operational state, indexes, caches and other rebuildable or disposable representations are permitted, provided their modification does not compromise required historical evidence. Preserve consequential historical records, including evaluation results and experiment state transitions. A normally disposable representation may itself be evidence if it is the subject of an experiment or necessary to reconstruct a consequential outcome.

The precise boundary between consequential historical records and disposable views may be configurable within authorised policies. Append-only behaviour does not require every temporary calculation or rebuildable cache to be preserved.

### 5B.5 Authority

Evidence, derived measurements, observations, interpretations, hypotheses, conclusions and authoritative requirements remain conceptually distinct. Recording information does not inherently confer authority upon it. An evaluator's conclusion is not itself authorisation to promote a configuration. These distinctions do not require every information type to be a first-class runner object.

### 5B.6 Protection

Evidence integrity requirements should be enforceable to an appropriate degree, particularly when evaluated systems have capabilities that could modify their own evidence. Distinguish application-level append-only conventions from independently enforced protection; do not claim guarantees beyond those provided. Simple mechanisms are acceptable initially, with stronger mechanisms introduced when justified.

### 5B.7 Authorised removal

Evidence may be removed or redacted under authorised policies, including privacy, security, retention or legal requirements. Such operations should be traceable where appropriate and permissible. Immutability is not an obligation to retain all information forever.

**Deferred:** particular schemas, storage mechanisms, integrity algorithms, analytical representations, concrete protection mechanisms, and detailed authorised retention/redaction policies (Section 5C).

---

## 5C. Artifact storage and retention — confirmed

### 5C.1 Artifact generality and storage

The runner supports preservation of discrete evidence artifacts in arbitrary supported formats without requiring domain-specific interpretation of their contents. Small pieces of evidence may be stored directly in records; other artifacts may be separately stored and referenced. No rigid distinction or size threshold is prescribed.

Begin with simple, independently useful storage mechanisms. Ordinary filesystem storage and self-contained execution directories are suitable initial approaches, without requiring a particular physical hierarchy or preventing later shared, distributed or remote storage. Introduce more sophisticated mechanisms only when justified.

### 5C.2 Preservation versus reference

Distinguish successfully preserved evidence, evidence preserved by another dependable mechanism, evidence merely located or referenced, and evidence known to exist but not successfully collected. A mutable or transient reference alone does not establish preservation. Copying into managed storage is a suitable initial approach when necessary.

### 5C.3 Storage efficiency

Prefer information-preserving optimisations, including lossless compression and exact deduplication where justified. Derived representations should not routinely replace original evidence. Lossless compression may be considered early if useful; deduplication and shared storage need not be introduced before practical requirements justify them.

### 5C.4 Retention and storage limitations

Initially retain managed evidence indefinitely, subject to authorised exceptional removal or redaction (including privacy, security or legal requirements). Introduce configurable removal and retention policies later when justified. Destructive retention decisions must operate within authorised policies; do not silently delete evidence or abandon required evidence collection.

When expected evidence cannot be preserved, including because of storage limitations, apply an explicit policy and report the limitation. Do not silently discard evidence, automatically remove older evidence without authorisation, or claim successful preservation when it did not occur. A simple initial policy that reports storage-related failures is sufficient; automatic storage management is not required. Distinguish evidence collection failure from process failure and retain available partial evidence in accordance with Section 4C.

### 5C.5 Identity and location

Evidence identity should not unnecessarily depend on its physical storage location. Moving or archiving evidence should not inherently invalidate its references. Stable identifiers and relative paths may suffice initially; distributed storage is not an initial requirement.

### 5C.6 Privacy, security and durability

Collection, access and retention policies are distinct. Sensitive evidence must be managed appropriately; known collection exclusions, redactions and removals should be recorded where permissible. Public availability of the runner's source does not imply public availability of its users' evidence.

Evidence storage should accommodate appropriate backup and recovery mechanisms without requiring the runner to implement its own comprehensive backup infrastructure. Existing backup mechanisms are an acceptable starting point.

**Deferred:** Specific directory layouts, databases, compression algorithms, deduplication mechanisms, configurable removal policy details, storage backends and automated archival or replication. These are not prescribed by this section.

---

## 5D. Provenance and reproducibility — confirmed (Batch A)

Provide stable references across executions, trials and experiments. Derived measurements and conclusions should be traceable to supporting evidence and derivation methods where practicable. Preserve intended and effective configuration, actual inputs and relevant environment state; identify unavailable information and external dependencies rather than claiming exact reproducibility. Simple identifiers, manifests and file references are suitable initially. Advanced provenance infrastructure is deferred until needed.

---

## 6. Experiment lifecycle — confirmed (Batch A)

Support preparation, active experimentation, pausing, completion and abandonment as conceptual states, without requiring a comprehensive state machine initially. Pilot executions test the experimental mechanism; preserve their evidence separately from effectiveness samples. Once effectiveness trials begin, shared configuration, variants, trial protocol and evaluation configuration remain fixed. Material changes require a separately identifiable revision or successor experiment; adaptive decisions expressly allowed by the committed protocol are not changes to that protocol. Experiments may span sessions, allowance resets and extended periods. Preserve failures, exclusions, interventions and deviations. Detailed mechanisms are deferred until operationally useful.

---

## 7. Trial protocols and scheduling — confirmed (Batch A)

Support general trial-protocol responsibilities: input selection, variant assignment, execution relationships, scheduling, constraints (including eligibility, budgets, priorities and dependencies), and trial progression. Enforce the declared protocol rather than a universal experimental methodology. Preserve assignment decisions and relevant evidence; do not silently reassign an allocated execution. Different methodologies may have different evidential strengths.

The initial practical programming protocol is online randomised matched pairing: prefer completing a compatible open pair when an eligible input arrives; otherwise create a pair and randomise assignment order. This is one supported protocol, not the definition of a trial or experiment. A simple implementation of one protocol is acceptable; a general protocol-definition language, advanced scheduling engine and adaptive-design machinery are deferred until justified. Multiple experiments and other protocol types remain within the broader vision.

---

## 8. Evaluation and analysis — confirmed (Batch A)

Evaluation remains independent of execution and may use deterministic programs, humans, agents or combinations. Possible dimensions include quality, reliability, efficiency, resource consumption, cost per accepted result (including unsuccessful attempts), generalisation and experimental fidelity. Preserve individual evaluation results and supporting evidence rather than only aggregates.

Distinguish the original evaluation under the committed experiment evaluation configuration from independently identifiable subsequent evaluations of preserved evidence, potentially using different criteria or methods. Subsequent evaluations must not silently replace original results. Enforce the declared protocol without imposing universal randomisation, sample size or stopping rules; do not imply equal evidential strength across methodologies. Advanced statistical analysis, automated stopping and other mechanisms are deferred until useful.

---

## 9. Configuration evolution — confirmed (Batch B)

Support the investigation and improvement of configurations without assuming a single universally optimal configuration. A control is a reference for comparison; a candidate is an alternative being investigated. Support recursive configuration development, including successive experiments on alternatives and recording ancestry where useful, consistent with immutable absolute configuration versions and complementary composition in Section 3. Selecting a configuration for further experimentation is distinct from selecting it for operational use.

The caller entirely owns adoption, promotion, incumbent designation and rollback decisions. The engine supplies configuration, execution, experimental and evaluation capabilities and supporting evidence; it need not manage preferred configurations or implement promotion policies. No promotion mechanism is required. Reconsider optional mechanisms only if operational experience justifies them. Detailed lineage infrastructure is deferred.

---

## 10. Interfaces and integration — confirmed (Batch B)

The CLI is the primary interface, including for external callers such as scripts, coding agents and learning systems. Support machine-readable inputs and outputs as needed. Avoid unnecessary coupling of core functionality to command-line parsing, terminal presentation or interactive prompts. An importable library is a potential additional interface, not a preferred replacement for the CLI; no public library API is required initially. Network services and graphical interfaces are possible future capabilities, not initial requirements.

Standalone operational execution is a fundamental capability in its own right, not merely a special case of experimentation. A caller may use established configurations without conducting an experiment, while benefiting from shared execution and evidence-preservation mechanisms. Caller-specific task management, intelligent delegation, learning and decisions about whether to experiment remain outside the engine's required responsibilities. Integrations may use caller-owned evidence across projects in accordance with Section 1.7.

---

## 11. Development and governance — confirmed (Batch B)

Follow the development and handoff conventions below: incremental operational usefulness, generality, empirically justified complexity, meaningful behavioural tests, independent review, operational validation, deliberate compatibility decisions, and vetted public contributions. The project owner retains authority over requirements, consequential architectural decisions and release acceptance; reversible implementation choices can be delegated within confirmed requirements.

The caller governs autonomous experimentation, setting objectives, permissions, applicable policies and adoption decisions. The engine provides mechanisms for enforcing declared protocols and applicable requirements and preserving evidence; experimental subjects operate within their configured capabilities and constraints. Do not conflate the engine with an autonomous learning or general task-orchestration system. Distinguish requirements that must be enforced from mechanisms that may be investigated and improved. Detailed governance frameworks and public extension APIs are deferred until justified.

---

## 12. Release scope and roadmap — confirmed (Batch C)

### 12.1 Vision, v1.0 and current-version scope

The full vision, the intended v1.0 release scope and the current point-version scope are distinct. The full specification guides architecture without requiring every envisaged capability in v1.0.

The intended v1.0 scope is a coherent, independently useful CLI-first experimentation engine providing five fundamental capabilities:

- **Execution:** Reliably execute arbitrary supported processes independently of experimentation.
- **Configuration:** Create, reuse, compose and preserve configurations.
- **Experimentation:** Conduct useful experiments through supported trial protocols.
- **Evidence:** Comprehensively preserve and retrieve available execution and experimental evidence, subject to the requirements and authorised policies in Section 5.
- **Evaluation:** Evaluate and compare results using caller-defined criteria.

Precise implementation depth remains negotiable. Distributed execution, autonomous learning, promotion mechanisms, a public library API, advanced statistical analysis and sophisticated extension systems are not required for v1.0.

### 12.2 Flexible capability roadmap

The following milestones express the proposed progression of useful capabilities, not an immutable allocation of features to software versions:

| Milestone | Operational capability |
| --- | --- |
| 1. Reliable existing runner | Complete the existing review workflow and resolve material outstanding evidence-collection problems. |
| 2. Generic execution | Execute different programs, agents and configurations through the same runner. |
| 3. Configuration management | Reuse immutable configuration versions and compose complementary parts. |
| 4. Basic experimentation | Define experiments, conduct pilots and organise executions into trials. |
| 5. Experimental scheduling | Manage incoming inputs, randomised matched pairs and concurrent experiments. |
| 6. Evaluation | Collect measurements, compare configurations and account for quality, reliability and cost. |
| 7. Integration and refinement | Integrate with the caller's learning system as a practical use case, address operational friction and consolidate for v1.0. |

The roadmap is flexible, including milestone ordering and version allocation; current-version scope is fixed once agreed, with changes requiring deliberate reconsideration rather than silent scope expansion. Evidence preservation, testing, documentation and integration progress throughout development rather than being postponed to the end. The caller's particular learning system is an integration use case, not a dependency of the general-purpose engine.

### 12.3 Development and acceptance

Agree on the next operationally useful increment and its acceptance criteria. Implement, independently review and test it, use it operationally, prioritise real problems and obtain the owner's operational green tick before declaring the intended version scope accepted. A release gate does not require satisfying every newly discovered wish-list item.

Sequential completion and acceptance of each change before starting another is the normal preferred practice, **not a mandatory dependency**. Development of the next change may begin while an earlier change awaits acceptance. Preserve visibility of outstanding validation, avoid treating pending work as accepted, and keep current-version scope and compatibility commitments intact. This flexibility does not remove the owner's authority over consequential decisions or version acceptance.

### 12.4 Immediate handoff

Stop exhaustive upfront theoretical review and resume progressive design alongside implementation. The first repo-aware assignment is an implementation audit, not a rewrite. Inspect the actual repository, identify supported functionality, verify which earlier operational problems still exist, identify material conflicts with confirmed requirements and propose the smallest useful next increment. Unimplemented future capabilities are not inherently current defects. Present consequential choices and obtain owner approval for the proposed increment before implementation. Each proposed increment also states what it does not cover: known gaps in the problem it addresses, and any case in which its records or output could appear more complete than they are. The owner then approves those limits along with the change.

---

## Development and handoff conventions already agreed

These are project-wide decisions from the preceding development discussion, updated by the confirmed Section 12 clarification. They complement the conceptual specification and approved release direction.

- Build a minimal usable point version and deploy it for real use. Claude Code is currently the operational consumer and feedback source for the runner's review use case.
- Collect and prioritise operational problems. Normally complete and validate one change before moving to the next, but this is a preference, not a mandatory blocking gate. Work may proceed while earlier changes await acceptance; keep pending validation visible.
- Obtain an operational green tick before declaring the current version's intended scope accepted. This does not require satisfying every new feature request or prohibit beginning further development before an individual change is accepted. Maintain fixed current-version scope unless explicitly reconsidered.
- Classify new requests against the roadmap. Do not automatically expand the current version to accommodate a wish-list item that belongs to a later version. Reconsider scope explicitly if a new requirement truly blocks the current version's purpose.
- Maintain backward compatibility with the deployed version during development. At point-version and major-version release boundaries, reconsider defaults deliberately, including compatibility and migration implications.
- Present viable alternatives, advantages, drawbacks and rationale before asking the project owner to make significant design decisions. Defer detailed implementation choices to the repo-aware agent where appropriate.
- Prefer meaningful behavioural tests and small, useful delivery increments to speculative infrastructure or excessive implementation-specific testing.
- Keep project guidance understandable without private conversations, and avoid committing personal paths, credentials or private evidence to a future public repository. Provide deterministic tests that do not inherently require paid AI accounts where feasible.

### Progressive design and implementation

Do not make completion of the full theoretical specification a prerequisite for useful development. Focus owner attention on consequential decisions; the foundational review is complete, and remaining details should be resolved when operationally relevant. Use progressive elaboration alongside implementation: select a useful capability, inspect actual code, resolve consequential questions, implement the smallest useful increment, independently review and test, use operationally, and record meaningful decisions. The owner retains project direction, foundational requirements, consequential design approval and release acceptance; repo-aware agents may make reversible implementation choices consistent with confirmed requirements. Escalate changes that materially restrict future capability, introduce substantial migration costs or alter requirements. Simple initial implementations are welcome; avoid both hard-coded conceptual restrictions and speculative abstraction layers. Previously identified implementation priorities must be verified against the current repository before treating them as outstanding.

## Review register and next steps

| Section | Subject | Review status |
| --- | --- | --- |
| 1 | Purpose and scope | Confirmed |
| 2A | Execution, experiment and trial protocol | Confirmed |
| 2B | Execution identities, sessions, inputs and external context | Confirmed |
| 3A | Complementary configuration parts and validation | Confirmed |
| 3B | Immutable configuration identity, versioning and reuse | Confirmed |
| 4A | Generic execution and extensibility | Confirmed |
| 4B | Execution environments, workspaces and isolation | Confirmed |
| 4C | Execution lifecycle and recovery responsibilities | Confirmed |
| 5A | Evidence scope and collection | Confirmed |
| 5B | Evidence representation and integrity | Confirmed |
| 5C | Artifact storage and retention | Confirmed |
| 5D | Provenance and reproducibility | Confirmed |
| 6 | Experiment lifecycle | Confirmed |
| 7 | Trial protocols and scheduling | Confirmed |
| 8 | Evaluation and analysis | Confirmed |
| 9–11 | Configuration evolution, interfaces and governance | Confirmed (Batch B) |
| 12 | Release scope and roadmap | Confirmed (Batch C) |

The foundational specification review is complete. Actual development status remains to be verified by the repo-aware implementation agent. The caller-owned evidence and integrated experimentation engine boundary is confirmed in Section 1.7.

## Revision history

| Specification revision | Date | Changes |
| --- | --- | --- |
| 0.1 | 2026-12-01 | Initial durable consolidation of confirmed Sections 1–4A and previously agreed development conventions. |
| 0.2 | 2026-12-01 | Confirmed Section 4B: environment/workspace distinction, configurable preparation, isolation and retention, full-working-tree Git snapshots, and configuration/input responsibilities. |
| 0.3 | 2026-12-14 | Consolidated confirmed Sections 4C, revised 5A (including evidence access independent of preservation), and 5B (including simple corrections and no premature diff system). Earlier sections and development conventions preserved. |
| 0.4 | 2026-12-14 | Confirmed Section 5C: simple initial storage, indefinite initial retention with configurable removal later, explicit policy and reporting for preservation limitations, privacy, location-independent identity and durability. |
| 0.5 | 2026-12-14 | Confirmed Batch A (5D–8), original and subsequent evaluation, declared-protocol enforcement, and progressive design alongside implementation. Earlier confirmed sections preserved. |
| 0.6 | 2026-12-14 | Confirmed Section 1.7: standalone or integrated experimentation engine, caller-owned evidence, and separation of caller, runner and experimental subject. Earlier confirmed requirements preserved. |
| 0.7 | 2026-12-14 | Confirmed Batch B (9–11): CLI-first, caller-owned promotion, recursive configuration development, standalone operational execution, and caller-governed autonomous experimentation. Earlier confirmed requirements preserved. |
| 0.8 | 2026-12-14 | Confirmed Batch C (12): five v1.0 capabilities, flexible roadmap with fixed current-version scope, operational acceptance without a compulsory per-change blocking gate, and audit-first handoff. Updated earlier development conventions to remove the superseded strict sequential gate. Sections 1–11 otherwise preserved. |
| 0.9 | 2026-12-21 | Section 12.4: each proposed increment states what it does not cover, including cases where its records could appear more complete than they are. |
