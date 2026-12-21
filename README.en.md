# GameAnalysisDecision

Original work by ZhongTyler is licensed under [MIT + NO CLAUDE (MITNC-1.0)](LICENSE). Section 2 excludes Anthropic and other defined parties. Independent users may choose their tools for their own non-Anthropic purposes. Third-party material and earlier versions retain their respective terms.

[简体中文](README.md)

Analyze game evidence and conditional design decisions.

This repository is the independent publication authority for GameAnalysisDecision. Start with the [domain guide](README.md) and the [module contract](module.json). Follow the listed runtime prerequisites. User projects, facts, accounts and runtime stay in user-owned locations. AWS and meta are optional collaboration and governance integrations.

```text
python .module/module_manager.py verify
python .module/module_manager.py related
python .module/module_manager.py audit --target <workspace> --modules <related-id>
python .module/module_manager.py fetch --target <workspace> --modules <related-id> --apply
```

Review existing workflows, ownership and interfaces before retrieval. The manager reuses a matching verified module and preserves existing directories and edits. Fetching a peer does not run its services or complete a business integration. See [cooperation](docs/module-cooperation.md) for handoff and recovery.

<!-- module-panorama:start -->
```mermaid
flowchart LR
    brainstorm["Brainstorm"]
    fromdemotospec["FromDemoToSpec"]
    game_analysis_decision["GameAnalysisDecision"]
    game_project["GameProject"]
    knowledge["Knowledge"]
    research["Research"]
    skills["Skills"]
    game_analysis_decision -.-> brainstorm
    game_analysis_decision -.-> fromdemotospec
    game_analysis_decision -.-> game_project
    game_analysis_decision -.-> knowledge
    game_analysis_decision -.-> research
    game_analysis_decision -.-> skills
```

虚线表示可选协作。具体用途与接口见 module.json 和协作说明。 / Dashed edges indicate optional cooperation. See module.json and the cooperation guide.
<!-- module-panorama:end -->

The [AWS overview](https://github.com/ZhongTyler/AgentWorkSpace) presents the full module network. This module retains original third-party notices and the reviewed 1.30.0 source record. Independent module versioning starts at 2.0.0.

## Bounded independent investigations

`node scripts/subagent-task.mjs --request <task.json>` prepares one bounded task from the existing professional selection. The optional Codex role is bundled with the module. See [host support and fallback](protocols/subagents.md). Actual invocation requires host discovery, supported execution tools and current authorization.

<!-- release:2.2.0 -->
Expands professional routes and dependency-specific completion criteria. The optional native runner distinguishes complete receipt, actual adoption and reasoned unused assets while preserving host-authorized normal/trial status. Users still ask natural questions.
[Release and recovery](docs/releases/2.2.0.md)
